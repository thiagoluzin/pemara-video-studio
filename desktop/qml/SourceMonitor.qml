import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia

// Source Monitor (plano Premiere, itens 6 / 145-151). Fala SOMENTE com os
// controllers via `media` (leitura de assets) e `timeline` (Insert/Overwrite/
// Lift/Extract). A previa usa um `MediaPlayer` do proprio QML, INDEPENDENTE
// do PlayerController do Programa: os dois monitores mostram coisas
// diferentes ao mesmo tempo (fonte x timeline), como no Premiere.
//
//   145 Source Monitor .... viewer separado antes de ir a timeline
//   146 Source In/Out ..... I/O marcam o recorte; Insert/Overwrite levam o
//                           recorte via insertAssetRange/overwriteAssetRange
//   147 Insert ............ empurra o que estava para a frente
//   148 Overwrite ......... cobre aparando o que colidir
//   149 Lift .............. remove a selecao sem fechar o vazio
//                           (= deleteSelected, que ja existe no core)
//   150 Extract ........... remove a selecao fechando o vazio
//                           (= rippleDeleteSelected, que ja existe)
//   151 Source Waveform ... barra de posicao + faixa In/Out. Onda real
//                           depende do cache de waveform (item 355); aqui a
//                           regiao e desenhada sobre a duracao do asset.
PvsPanel {
    id: fonte
    objectName: "sourceMonitor"
    property bool compact: height < 360
    readonly property real minimumUsableHeight: 260
    padding: compact ? 6 : Theme.pad
    spacing: compact ? 3 : 10
    clip: true
    required property var media
    required property var timeline
    readonly property var transport: media.sourceTransport
    function syncTransport() {
        var asset = fonte.assetAtual();
        transport.configure(fonte.assetId, asset ? asset.kind : "",
                            asset ? Number(asset.fps || timeline.fps || 30) : 30);
    }
    Component.onCompleted: { transport.attach(mp); syncTransport(); }
    Connections {
        target: fonte.transport
        function onErrorOccurred(message) { fonte.lastError = message; }
    }

    property string assetId: ""
    signal contentOpened()
    // Recorte de origem em segundos. -1 = nao marcado (= arquivo inteiro).
    property real sourceIn: -1
    property real sourceOut: -1
    property string lastError: ""
    property string targetTrackId: ""
    property int assemblyMode: 0
    property string audioTargetTrackId: "voice"
    readonly property bool canSeparateAV: assetAtual() !== null && assetAtual().kind === "video" && audioStreams.length > 0
    onCanSeparateAVChanged: {
        if (!canSeparateAV) fonte.assemblyMode = 0;
    }
    readonly property var audioDestinationTracks: {
        var selected = selectedTarget();
        var path = JSON.stringify(selected ? selected.compositionPath || [] : []);
        return (timeline.displayTracks || timeline.tracks || []).filter(t =>
            ["voice", "music", "sfx"].indexOf(t.kind) >= 0 && JSON.stringify(t.compositionPath || []) === path);
    }
    onAudioDestinationTracksChanged: {
        if (!audioDestinationTracks.some(t => t.trackId === audioTargetTrackId))
            audioTargetTrackId = audioDestinationTracks.length ? audioDestinationTracks[0].trackId : "";
    }
    property var pendingReload: null
    property int selectedAudioStream: -1
    property real imageDurationSeconds: timeline ? timeline.defaultImageDuration : 4
    property var audioChoices: ({})
    property string selectedAudioDescriptor: "null"
    readonly property var audioStreams: sourceAudioStreams()
    readonly property string audioChoiceKey: fonte.assetId + "|" + JSON.stringify(fonte.audioStreams)
    readonly property bool imageAsset: assetAtual() !== null && assetAtual().kind === "image"
    readonly property bool loaded: mp.mediaStatus === MediaPlayer.LoadedMedia || mp.mediaStatus === MediaPlayer.BufferedMedia
                                  || mp.mediaStatus === MediaPlayer.EndOfMedia
    readonly property bool canTransport: assetId !== "" && !imageAsset && loaded && mp.duration > 0 && pendingReload === null
    readonly property bool canMark: canTransport && transport.frameReady
    readonly property var destinationTracks: availableTracks()
    readonly property bool internalTarget: selectedTarget() !== null && selectedTarget().compositionPath.length > 0
    readonly property bool intervalMarked: timeline.region.in !== undefined && timeline.region.out !== undefined
        && timeline.region.out > timeline.region.in
    readonly property bool modalOpen: seletor.popup.visible || targetTrack.popup.visible || audioTrack.popup.visible || assemblyChoice.popup.visible || audioDestination.popup.visible
    onLoadedChanged: { Qt.callLater(fonte.applyPendingReload); Qt.callLater(fonte.applySelectedAudio); }

    title: fonte.compact ? "" : "Fonte"
    subtitle: fonte.assetId === "" ? "Escolha um arquivo da Biblioteca" : fonte.nomeDoAsset()

    function nomeDoAsset() {
        var lista = fonte.media.assets || [];
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].assetId === fonte.assetId)
                return lista[i].name;
        }
        return "Arquivo";
    }

    function assetAtual() {
        var lista = fonte.media.assets || [];
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].assetId === fonte.assetId)
                return lista[i];
        }
        return null;
    }

    function duracao() {
        var a = fonte.assetAtual();
        return a ? Number(a.duration || 0) : 0;
    }

    function arquivoUrl() {
        var asset = fonte.assetAtual();
        if (!asset)
            return "";
        return String(fonte.media.sourcePlayableUrl(asset.assetId, fonte.selectedAudioStream) || "");
    }

    function sourceAudioStreams() {
        var asset = fonte.assetAtual();
        if (!asset || !asset.hasAudio) return [];
        return asset.audioStreams && asset.audioStreams.length ? asset.audioStreams
               : [{ ordinal: 0, label: "1 · Áudio original" }];
    }

    function applySelectedAudio() {
        if (!fonte.loaded) return;
        if (fonte.selectedAudioStream < 0)
            mp.activeAudioTrack = -1;
        else if (mp.audioTracks.length > fonte.selectedAudioStream)
            mp.activeAudioTrack = fonte.selectedAudioStream;
    }

    function selectAudio(index) {
        var stream = fonte.audioStreams[index];
        if (!stream) return false;
        fonte.selectedAudioStream = stream.ordinal;
        fonte.selectedAudioDescriptor = JSON.stringify(stream);
        var choices = Object.assign({}, fonte.audioChoices);
        choices[fonte.audioChoiceKey] = stream.ordinal;
        fonte.audioChoices = choices;
        fonte.refreshOpenedAsset();
        fonte.applySelectedAudio();
        return true;
    }

    function refreshOpenedAsset() {
        fonte.syncTransport();
        if (fonte.assetId === "") return;
        if (!fonte.assetAtual()) { fonte.openAsset(""); return; }
        var selected = fonte.audioStreams.find(s => s.ordinal === fonte.selectedAudioStream) || null;
        var changedSelection = fonte.selectedAudioDescriptor !== JSON.stringify(selected);
        if (changedSelection)
            fonte.restoreAudioChoice();
        fonte.applySelectedAudio();
        if (fonte.imageAsset) return;
        var encodedUrl = fonte.arquivoUrl();
        if (encodedUrl === "") {
            fonte.clearUnavailableSource();
            return;
        }
        var nextUrl = Qt.resolvedUrl(encodedUrl).toString();
        if (mp.source.toString() === nextUrl) return;
        fonte.pendingReload = { assetId: fonte.assetId, projectId: fonte.media.projectId,
                                url: nextUrl, position: Math.round(fonte.transport.position * 1000),
                                notice: changedSelection ? "As faixas de áudio mudaram. Revise a escolha." : "" };
        // Changing the underlying file pauses the Source while its decoder reloads.
        fonte.transport.pause();
        mp.source = encodedUrl;
    }

    function clearUnavailableSource() {
        fonte.pendingReload = null;
        fonte.transport.stop(); mp.source = "";
        fonte.lastError = "Arquivo da fonte indisponível. Religue a mídia na Biblioteca.";
    }

    function applyPendingReload() {
        var pending = fonte.pendingReload;
        if (!pending || !fonte.loaded || mp.duration <= 0) return;
        if (pending.assetId !== fonte.assetId || pending.projectId !== fonte.media.projectId
                || pending.url !== mp.source.toString()
                || pending.url !== Qt.resolvedUrl(fonte.arquivoUrl()).toString()) return;
        fonte.pendingReload = null;
        var end = mp.duration / 1000;
        if (fonte.sourceIn >= end || fonte.sourceOut > end) {
            fonte.sourceIn = -1; fonte.sourceOut = -1;
            fonte.lastError = "A duração da fonte mudou. Revise os pontos In/Out.";
        } else {
            fonte.lastError = pending.notice || "";
        }
        fonte.transport.pause();
        fonte.transport.seek(Math.min(pending.position, mp.duration) / 1000);
        fonte.applySelectedAudio();
    }

    function fmt(s) {
        s = Math.max(0, Number(s || 0));
        var m = Math.floor(s / 60);
        var r = (s % 60).toFixed(1);
        var rs = r < 10 ? "0" + r : r;
        return (m < 10 ? "0" + m : m) + ":" + rs;
    }

    function trilhaPara(kind) {
        return kind === "audio" ? "voice" : "video";
    }

    function availableTracks() {
        var asset = fonte.assetAtual();
        if (!asset) return [];
        var kinds = asset.kind === "audio" || fonte.assemblyMode === 2 ? ["voice", "music", "sfx"]
                    : fonte.assemblyMode === 1 ? ["video"] : ["video", "overlay"];
        var tracks = fonte.timeline.displayTracks || fonte.timeline.tracks || [];
        return tracks.filter(t => kinds.indexOf(t.kind) >= 0).map(t => ({
            trackId: t.trackId, kind: t.kind, compositionPath: t.compositionPath || [], locked: !!t.locked || !!t.inheritedLocked,
            name: String(t.name || t.trackId) + (t.locked || t.inheritedLocked ? " · bloqueada" : "")
        }));
    }

    function selectedTarget() {
        return fonte.destinationTracks.find(t => t.trackId === fonte.targetTrackId) || null;
    }

    // Abre um asset da Biblioteca no monitor (usado pelo botao da MediaBin
    // e pelo ComboBox). Trocar de arquivo limpa o recorte anterior.
    function restoreAudioChoice() {
        var remembered = fonte.audioChoices[fonte.audioChoiceKey];
        fonte.selectedAudioStream = fonte.audioStreams.some(s => s.ordinal === remembered)
                ? remembered : (fonte.audioStreams.length ? fonte.audioStreams[0].ordinal : -1);
        fonte.selectedAudioDescriptor = JSON.stringify(
            fonte.audioStreams.find(s => s.ordinal === fonte.selectedAudioStream) || null);
    }

    function openAsset(id) {
        fonte.imageDurationSeconds = fonte.timeline.defaultImageDuration;
        fonte.pendingReload = null;
        fonte.assetId = String(id || "");
        fonte.assemblyMode = 0;
        fonte.restoreAudioChoice();
        fonte.sourceIn = -1;
        fonte.sourceOut = -1;
        fonte.lastError = "";
        fonte.syncTransport();
        fonte.transport.stop();
        var tracks = fonte.availableTracks();
        if (!tracks.some(t => t.trackId === fonte.targetTrackId))
            fonte.targetTrackId = tracks.length ? tracks[0].trackId : "";
        var sourceUrl = fonte.imageAsset ? "" : fonte.arquivoUrl();
        mp.source = sourceUrl;
        if (fonte.assetId !== "" && !fonte.imageAsset && sourceUrl === "")
            fonte.clearUnavailableSource();
    }

    function openSearchResult(result) {
        if (!result || result.projectId !== fonte.media.projectId) return false;
        fonte.openAsset(result.assetId);
        if (!fonte.assetAtual()) return false;
        if (fonte.audioStreams.length) {
            fonte.selectedAudioStream = Math.max(0, Math.min(fonte.audioStreams.length - 1, Number(result.audioStream || 0)));
            mp.source = fonte.arquivoUrl();
        }
        fonte.sourceIn = Math.max(0, Number(result.start || 0));
        fonte.sourceOut = Math.max(fonte.sourceIn, Number(result.end || 0));
        if (!fonte.imageAsset) {
            fonte.pendingReload = {assetId:fonte.assetId, projectId:fonte.media.projectId,
                url:mp.source.toString(), position:Math.round(fonte.sourceIn*1000), notice:"Trecho encontrado na busca por conteúdo."};
            Qt.callLater(fonte.applyPendingReload);
        }
        fonte.contentOpened();
        return true;
    }

    Connections {
        target: fonte.media.contentSearch
        function onOpenRequested(result) { fonte.openSearchResult(result); }
    }

    function marcarIn() {
        if (!fonte.canMark) { fonte.lastError = "Aguarde o carregamento da fonte."; return false; }
        fonte.sourceIn = Math.max(0, fonte.transport.position);
        if (fonte.sourceOut >= 0 && fonte.sourceOut <= fonte.sourceIn)
            fonte.sourceOut = -1;
        fonte.lastError = "";
        return true;
    }

    function marcarOut() {
        if (!fonte.canMark) { fonte.lastError = "Aguarde o carregamento da fonte."; return false; }
        var t = Math.max(0, fonte.transport.position);
        if (fonte.sourceIn >= 0 && t <= fonte.sourceIn) {
            fonte.lastError = "Out precisa vir depois do In.";
            return false;
        }
        fonte.sourceOut = t;
        fonte.lastError = "";
        return true;
    }

    function irPara(t) { return fonte.transport.seek(t); }
    function seekBoundary(end) { return fonte.canTransport && fonte.transport.boundary(end); }
    function togglePlayback() {
        if (!fonte.canTransport) { fonte.lastError = "Aguarde o carregamento da fonte."; return false; }
        fonte.applySelectedAudio();
        return fonte.transport.toggle();
    }
    function pausePlayback() { return fonte.transport.pause(); }
    function jkl(direction, shuttle) {
        if (!fonte.canTransport) { fonte.lastError = "Aguarde o carregamento da fonte."; return false; }
        fonte.applySelectedAudio();
        return fonte.transport.jkl(direction, shuttle);
    }
    function stepFrames(count) { return fonte.canTransport && fonte.transport.step(count); }

    function inserir(sobrescrever) {
        var a = fonte.assetAtual();
        if (!a) {
            fonte.lastError = "Escolha um arquivo primeiro.";
            return;
        }
        var target = fonte.selectedTarget();
        if (!target) { fonte.lastError = "Escolha uma faixa de destino."; return; }
        if (target.locked) { fonte.lastError = "A faixa de destino está bloqueada."; return; }
        if (!fonte.imageAsset && !fonte.canMark) { fonte.lastError = "Aguarde o carregamento da fonte."; return; }
        if (fonte.selectedAudioStream >= 0 && mp.activeAudioTrack !== fonte.selectedAudioStream) {
            fonte.lastError = "O áudio escolhido ainda não está disponível na prévia.";
            return;
        }
        var trilha = target.trackId;
        var noPlayhead = fonte.timeline.playhead;
        var ok;
        if (fonte.assemblyMode === 1) {
            var audioTarget = fonte.audioDestinationTracks.find(t => t.trackId === fonte.audioTargetTrackId);
            if (!audioTarget) { fonte.lastError = "Escolha o destino do áudio."; return; }
            if (audioTarget.locked) { fonte.lastError = "A faixa de áudio está bloqueada."; return; }
            ok = fonte.timeline.assembleSourceAVRange(a.assetId, trilha, audioTarget.trackId, noPlayhead,
                    fonte.sourceIn, fonte.sourceOut, fonte.selectedAudioStream, sobrescrever);
        } else if (fonte.assemblyMode === 2) {
            ok = fonte.timeline.assembleSourceAudioRange(a.assetId, trilha, noPlayhead,
                    fonte.sourceIn, fonte.sourceOut, fonte.selectedAudioStream, sobrescrever);
        } else if (sobrescrever)
            ok = fonte.timeline.overwriteAssetRange(a.assetId, trilha, noPlayhead, fonte.sourceIn, fonte.sourceOut,
                                                   fonte.selectedAudioStream, fonte.imageAsset ? fonte.imageDurationSeconds : -1);
        else
            ok = fonte.timeline.insertAssetRange(a.assetId, trilha, noPlayhead, fonte.sourceIn, fonte.sourceOut,
                                                fonte.selectedAudioStream, fonte.imageAsset ? fonte.imageDurationSeconds : -1);
        if (!ok)
            fonte.lastError = "A inserção falhou (veja a mensagem da timeline).";
        else
            fonte.lastError = "";
    }

    MediaPlayer {
        Component.onCompleted: playerController.observeDecoderPlayer(this)
        id: mp
        objectName: "sourceMediaPlayer"
        audioOutput: AudioOutput {}
        videoOutput: voFonte
        onDurationChanged: Qt.callLater(fonte.applyPendingReload)
        onTracksChanged: Qt.callLater(fonte.applySelectedAudio)
        onErrorOccurred: (error, errorString) => {
            fonte.pendingReload = null;
            if (String(fonte.arquivoUrl()) !== "")
                fonte.lastError = String(errorString || "Não foi possível pré-visualizar.").slice(0, 200);
        }
    }

    Connections {
        target: fonte.media
        function onAssetsChanged() { fonte.refreshOpenedAsset(); }
        function onProjectChanged() {
            fonte.pendingReload = null;
            fonte.transport.stop(); mp.source = "";
            fonte.assetId = ""; fonte.sourceIn = -1; fonte.sourceOut = -1;
            fonte.targetTrackId = ""; fonte.lastError = "";
            fonte.assemblyMode = 0; fonte.audioTargetTrackId = "voice";
            fonte.selectedAudioStream = -1; fonte.audioChoices = ({});
            fonte.selectedAudioDescriptor = "null";
            fonte.imageDurationSeconds = fonte.timeline.defaultImageDuration;
        }
    }

    onVisibleChanged: { if (!visible && fonte.assetId !== "") fonte.transport.pause(); }

    RowLayout {
        Layout.fillWidth: true
        visible: fonte.canSeparateAV
        ComboBox {
            id: assemblyChoice
            objectName: "sourceAssemblyMode"
            Layout.fillWidth: true
            model: ["Vídeo com áudio", "Vídeo + áudio separado", "Só áudio"]
            currentIndex: fonte.assemblyMode
            onActivated: {
                fonte.assemblyMode = currentIndex;
                var tracks = fonte.availableTracks();
                if (!tracks.some(t => t.trackId === fonte.targetTrackId))
                    fonte.targetTrackId = tracks.length ? tracks[0].trackId : "";
            }
        }
        ComboBox {
            id: audioDestination
            objectName: "sourceAudioDestination"
            visible: fonte.assemblyMode === 1
            Layout.fillWidth: true
            model: fonte.audioDestinationTracks
            textRole: "name"
            currentIndex: fonte.audioDestinationTracks.findIndex(t => t.trackId === fonte.audioTargetTrackId)
            displayText: currentIndex >= 0 ? "Destino áudio: " + currentText : "Escolher áudio…"
            onActivated: fonte.audioTargetTrackId = fonte.audioDestinationTracks[currentIndex].trackId
        }
    }

    RowLayout {
      Layout.fillWidth: true
      spacing: 6
      ComboBox {
        id: seletor
        objectName: "sourceAssetChooser"
        Layout.fillWidth: true
        Layout.minimumWidth: 100
        Layout.preferredHeight: Theme.controlHeight
        model: fonte.media.assets
        textRole: "name"
        currentIndex: {
            var lista = fonte.media.assets || [];
            for (var i = 0; i < lista.length; i++) {
                if (lista[i].assetId === fonte.assetId)
                    return i;
            }
            return -1;
        }
        displayText: currentIndex >= 0 ? currentText : "Escolher arquivo…"
        onActivated: {
            var lista = fonte.media.assets || [];
            if (currentIndex >= 0 && currentIndex < lista.length)
                fonte.openAsset(lista[currentIndex].assetId);
        }
      }
      ComboBox {
        id: targetTrack
        objectName: "sourceTargetTrack"
        Layout.fillWidth: true
        Layout.minimumWidth: 100
        Layout.preferredWidth: 120
        Layout.preferredHeight: Theme.controlHeight
        model: fonte.destinationTracks
        textRole: "name"
        currentIndex: fonte.destinationTracks.findIndex(t => t.trackId === fonte.targetTrackId)
        displayText: currentIndex >= 0 ? "Destino: " + currentText : "Escolher faixa…"
        onActivated: fonte.targetTrackId = fonte.destinationTracks[currentIndex].trackId
      }
      ComboBox {
        id: audioTrack
        visible: !fonte.imageAsset
        objectName: "sourceAudioTrack"
        Layout.fillWidth: true
        Layout.minimumWidth: 100
        Layout.preferredWidth: 140
        Layout.preferredHeight: Theme.controlHeight
        model: fonte.audioStreams
        textRole: "label"
        enabled: fonte.canMark && fonte.audioStreams.length > 0
        currentIndex: fonte.audioStreams.findIndex(s => s.ordinal === fonte.selectedAudioStream)
        displayText: currentIndex >= 0 ? "Áudio: " + currentText : "Sem áudio"
        onActivated: fonte.selectAudio(currentIndex)
      }
      SpinBox {
        id: imageDuration
        objectName: "sourceImageDuration"
        visible: fonte.imageAsset
        Layout.fillWidth: true
        Layout.minimumWidth: 100
        Layout.preferredWidth: 140
        Layout.preferredHeight: Theme.controlHeight
        from: 1
        to: 36000
        value: Math.round(fonte.imageDurationSeconds * 10)
        editable: true
        textFromValue: function(v) { return (v / 10).toFixed(1) + " s"; }
        valueFromText: function(t) {
            var text = String(t).replace(/\s*s\s*$/i, "").trim();
            if (text === "") return imageDuration.value;
            var seconds = Number(text.replace(",", "."));
            return isFinite(seconds) ? Math.round(seconds * 10) : imageDuration.value;
        }
        validator: RegularExpressionValidator { regularExpression: /[0-9]{1,4}([.,][0-9])?(\s*s)?/ }
        onValueModified: fonte.imageDurationSeconds = value / 10
        Accessible.name: "Duração da imagem em segundos"
        ToolTip.text: "Duração da imagem em segundos"
        ToolTip.visible: hovered
      }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: fonte.compact ? (fonte.lastError === "" ? 40 : 8) : 80
        Layout.preferredHeight: 160
        radius: Theme.radiusSm
        clip: true
        color: Theme.stage

        VideoOutput {
            id: voFonte
            objectName: "sourceVideoOutput"
            visible: !fonte.imageAsset
            anchors.fill: parent
            anchors.margins: 2
            fillMode: VideoOutput.PreserveAspectFit
        }

        Image {
            anchors.fill: parent
            anchors.margins: 2
            visible: fonte.imageAsset
            source: fonte.imageAsset ? fonte.arquivoUrl() : ""
            fillMode: Image.PreserveAspectFit
        }

        Label {
            anchors.centerIn: parent
            visible: fonte.assetId === ""
            text: "Nenhum arquivo aberto"
            color: Theme.muted
            font.pixelSize: Theme.fontMd
        }
    }

    // Barra de posicao com a faixa In/Out (item 151: regiao sobre a duracao;
    // onda real quando o cache de waveform existir — item 355).
    Item {
        Layout.fillWidth: true
        Layout.preferredHeight: 26
        visible: fonte.assetId !== ""

        Rectangle {
            anchors.fill: parent
            radius: 4
            color: Theme.surface2
            border.width: 1
            border.color: Theme.lineSoft
        }
        Rectangle {
            visible: fonte.sourceIn >= 0
            x: parent.width * Math.min(1, fonte.sourceIn / Math.max(0.001, fonte.duracao()))
            width: {
                var d = Math.max(0.001, fonte.duracao());
                var ini = fonte.sourceIn >= 0 ? fonte.sourceIn : 0;
                var fim = fonte.sourceOut >= 0 ? fonte.sourceOut : d;
                return Math.max(2, parent.width * (fim - ini) / d);
            }
            height: parent.height
            radius: 4
            color: Theme.regionBand
            border.width: 1
            border.color: Theme.marker
        }
        Rectangle {
            x: parent.width * (mp.duration > 0 ? fonte.transport.position * 1000 / mp.duration : 0) - 1
            width: 2
            height: parent.height
            color: Theme.text
        }
        MouseArea {
            anchors.fill: parent
            onClicked: (mouse) => {
                if (mp.duration > 0)
                    fonte.transport.seek(mp.duration / 1000 * mouse.x / width);
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Label {
            objectName: "sourceTransportIndicator"
            text: fonte.fmt(fonte.transport.position) + " / " + fonte.fmt(fonte.duracao())
                  + (fonte.transport.label ? " · " + fonte.transport.label : "")
                  + (fonte.transport.busy ? " · quadros…" : "")
            elide: Text.ElideRight
            Layout.minimumWidth: 0
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            Layout.fillWidth: true
        }
        Label {
            visible: fonte.sourceIn >= 0 || fonte.sourceOut >= 0
            text: "In " + (fonte.sourceIn >= 0 ? fonte.fmt(fonte.sourceIn) : "--")
                  + " · Out " + (fonte.sourceOut >= 0 ? fonte.fmt(fonte.sourceOut) : "--")
            color: Theme.marker
            font.pixelSize: Theme.fontSm
        }
    }

    // Transporte da fonte.
    GridLayout {
        Layout.fillWidth: true
        columns: 5
        columnSpacing: 3
        PvsButton {
            id: btTocSrc
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            objectName: "sourcePlayPause"
            text: fonte.transport.playing ? "Pausar" : "Reproduzir"
            small: true
            variant: "primary"
            enabled: fonte.canTransport
            onClicked: fonte.togglePlayback()
            ToolTip.text: text
            ToolTip.visible: hovered
        }
        PvsButton {
            id: btStopSrc
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            objectName: "sourceStop"
            text: "⏹"
            small: true
            enabled: fonte.assetId !== ""
            ToolTip.text: "Parar"
            ToolTip.visible: btStopSrc.hovered
            onClicked: { fonte.pendingReload = null; fonte.transport.stop(); }
        }
        PvsButton {
            id: btIn
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            objectName: "sourceMarkIn"
            text: "I · In"
            small: true
            enabled: fonte.canMark
            ToolTip.text: "Marcar entrada (I)"
            ToolTip.visible: btIn.hovered
            onClicked: fonte.marcarIn()
        }
        PvsButton {
            id: btOut
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            objectName: "sourceMarkOut"
            text: "O · Out"
            small: true
            enabled: fonte.canMark
            ToolTip.text: "Marcar saída (O)"
            ToolTip.visible: btOut.hovered
            onClicked: fonte.marcarOut()
        }
        PvsButton {
            id: btLimpa
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            text: "Limpar"
            small: true
            variant: "ghost"
            enabled: fonte.sourceIn >= 0 || fonte.sourceOut >= 0
            ToolTip.text: "Limpar In/Out"
            ToolTip.visible: btLimpa.hovered
            onClicked: { fonte.sourceIn = -1; fonte.sourceOut = -1; }
        }
    }

    // Edicao: Insert / Overwrite / Lift / Extract.
    GridLayout {
        Layout.fillWidth: true
        columns: 4
        columnSpacing: 3
        PvsButton {
            id: btInsert
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            objectName: "sourceInsert"
            text: "Inserir"
            small: true
            enabled: fonte.assetId !== ""
            ToolTip.text: "Insert no playhead (empurra o resto)"
            ToolTip.visible: btInsert.hovered
            onClicked: fonte.inserir(false)
        }
        PvsButton {
            id: btOver
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            objectName: "sourceOverwrite"
            text: "Sobrescrever"
            small: true
            enabled: fonte.assetId !== ""
            ToolTip.text: "Overwrite no playhead (cobre o que colidir)"
            ToolTip.visible: btOver.hovered
            onClicked: fonte.inserir(true)
        }
        PvsButton {
            id: btLift
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            text: "Lift"
            small: true
            variant: "ghost"
            ToolTip.text: "Remove a seleção sem fechar o vazio (Delete)"
            ToolTip.visible: btLift.hovered
            onClicked: fonte.timeline.deleteSelected()
        }
        PvsButton {
            id: btExtract
            objectName: "sourceExtractRegion"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: 1
            text: fonte.internalTarget ? "Extrair In/Out" : "Extrair"
            enabled: !fonte.internalTarget || fonte.intervalMarked
            small: true
            variant: "ghost"
            ToolTip.text: fonte.internalTarget ? "Extrai In/Out da faixa interna, respeitando seu Sync Lock" : "Remove a seleção fechando o vazio (Shift+Delete)"
            ToolTip.visible: btExtract.hovered
            onClicked: {
                if (fonte.internalTarget) fonte.timeline.extractSourceRange(fonte.targetTrackId,
                    fonte.timeline.region.in, fonte.timeline.region.out - fonte.timeline.region.in);
                else fonte.timeline.rippleDeleteSelected();
            }
        }
    }

    Label {
        visible: fonte.lastError !== ""
        text: fonte.lastError
        color: Theme.red
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
        Layout.fillWidth: true
    }
}
