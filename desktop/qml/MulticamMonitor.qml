import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia

// Monitor Multicam (item 20). Fala SOMENTE com `multicamController`.
//
//   - escolhe a fonte multicam (ja sincronizada por in/out, timecode,
//     marker ou audio);
//   - mostra a GRADE de angulos e troca ao vivo (clique ou teclas 1..9);
//   - "Gravar corte" empilha {angulo ativo, inicio, duracao} sem tocar na
//     timeline;
//   - "Aplicar na timeline" manda os cortes de uma vez (overwrite).
PvsPanel {
    id: multi
    objectName: "multicamMonitor"
    clip: true
    required property var controller
    required property var media
    required property var timeline

    property real cutDuration: 2

    title: "Multicam"
    subtitle: multi.controller === null || multi.controller === undefined
              ? "Indisponível"
              : (multi.controller.sourceId === ""
                 ? "Escolha ou crie uma fonte multicam"
                 : (multi.controller.sourceId.substring(0, 8) + " · "
                    + multi.controller.angles.length + " ângulos"))

    readonly property var transport: controller.transport
    property var audioChoices: ({})
    readonly property var activeAsset: {
        var a=multi.anguloAtivo();
        return a ? (media.assets || []).find(asset => asset.assetId === a.assetId) || null : null;
    }
    readonly property var audioStreams: activeAsset && activeAsset.hasAudio ? (activeAsset.audioStreams || []) : []
    readonly property int selectedAudioStream: {
        var a=multi.anguloAtivo();
        if (!a || !audioStreams.length) return -1;
        var saved=audioChoices[a.assetId];if (saved===undefined) saved=a.audioStream;
        return audioStreams.some(row => row.ordinal === saved) ? saved : audioStreams[0].ordinal;
    }
    readonly property bool modalOpen: seletor.popup.visible || audioTrack.popup.visible || targetVideo.popup.visible || targetAudio.popup.visible || settingsDialog.visible || createDialog.visible || cutDialog.visible
    property string videoTrackId: ""
    property string audioTrackId: ""
    readonly property var videoTracks: (timeline.tracks || []).filter(t => t.kind==="video")
    readonly property var audioTracks: (timeline.tracks || []).filter(t => ["voice","music","sfx"].indexOf(t.kind)>=0)
    readonly property string chosenVideoTrack: videoTracks.some(t => t.trackId===videoTrackId) ? videoTrackId : (videoTracks.length ? videoTracks[0].trackId : "")
    readonly property string chosenAudioTrack: audioTracks.some(t => t.trackId===audioTrackId) ? audioTrackId : (audioTracks.length ? audioTracks[0].trackId : "")
    MulticamCreateDialog {id:createDialog;parent:Overlay.overlay;anchors.centerIn:parent;controller:multi.controller;media:multi.media}
    MulticamSettingsDialog {id:settingsDialog;parent:Overlay.overlay;anchors.centerIn:parent;controller:multi.controller;media:multi.media}
    MulticamCutDialog {id:cutDialog;parent:Overlay.overlay;anchors.centerIn:parent;controller:multi.controller}

    Component.onCompleted: { transport.attach(mpMulti); transport.setVisible(visible); syncTransport(); }
    onVisibleChanged: transport.setVisible(visible)
    function syncTransport() {
        var a=anguloAtivo();var asset=a ? (media.assets || []).find(row => row.assetId === a.assetId) : null;
        if (!a || !asset) { transport.clear(); return; }
        var end=0;
        (controller.angles || []).forEach(row => {end=Math.max(end,Number(row.offset || 0)+Number(row.outPoint)-Number(row.inPoint || 0));});
        var streams=asset.hasAudio ? (asset.audioStreams || []) : [];
        var remembered=audioChoices[a.assetId];if (remembered===undefined) remembered=a.audioStream;
        var selected=streams.some(row => row.ordinal === remembered) ? remembered : (streams.length ? streams[0].ordinal : -1);
        transport.configure({sourceId:controller.sourceId,angleId:a.angleId,assetId:a.assetId,
            url:String(media.sourcePlayableUrl(a.assetId,selected) || ""),offset:Number(a.offset || 0),inPoint:Number(a.inPoint || 0),
            outPoint:Number(a.outPoint || asset.duration),fps:Number(asset.fps || 30),duration:end,
            audioStream:selected});
    }
    function selectAudio(index) {
        var a=anguloAtivo();var row=audioStreams[index];if (!a || !row) return false;
        var choices=Object.assign({},audioChoices);choices[a.assetId]=row.ordinal;audioChoices=choices;
        syncTransport();return true;
    }
    Connections {
        target: multi.controller
        function onAnglesChanged() {multi.syncTransport();}
        function onActiveAngleChanged() {multi.syncTransport();}
        function onProjectChanged() {multi.audioChoices=({});multi.transport.clear();}
        function onSettingsSaved() {multi.audioChoices=({});multi.syncTransport();}
    }
    Connections {target:multi.media;function onAssetsChanged() {multi.syncTransport();}}

    function nomeDaFonte(id) {
        var lista = multi.controller.sources || [];
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].multicamId === id)
                return lista[i].name;
        }
        return "";
    }

    // Angulo ativo (Camera View / Live Switching).
    function anguloAtivo() {
        if (multi.controller === null)
            return null;
        var lista = multi.controller.angles || [];
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].angleId === multi.controller.activeAngleId)
                return lista[i];
        }
        return null;
    }

    function arquivoAtivo() {
        var a = multi.anguloAtivo();
        if (!a || !a.assetId || multi.media === null || multi.media === undefined)
            return "";
        // The media controller owns encoded local URLs and proxy/audio compatibility.
        return String(multi.media.sourcePlayableUrl(a.assetId,multi.selectedAudioStream) || "");
    }

    function nomeAtivo() {
        var a = multi.anguloAtivo();
        return a ? String(a.name || "") : "";
    }

    function indiceDoAngulo(id) {
        if (multi.controller === null)
            return -1;
        var lista = multi.controller.angles || [];
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].angleId === id)
                return i;
        }
        return -1;
    }

    function fmt(s) {
        s = Math.max(0, Number(s || 0));
        var m = Math.floor(s / 60);
        var r = (s % 60).toFixed(3);
        var rs = r < 10 ? "0" + r : r;
        return (m < 10 ? "0" + m : m) + ":" + rs;
    }

    function ensureControlVisible(item) {
        if (!item || !contentScroll.contentItem) return;
        var p=item.mapToItem(bodyColumn,0,0);
        var top=contentScroll.contentItem.contentY;
        var end=p.y+item.height;
        if (p.y<top) top=p.y;
        else if (end>top+contentScroll.availableHeight) top=end-contentScroll.availableHeight;
        contentScroll.contentItem.contentY=Math.max(0,Math.min(top,bodyColumn.height-contentScroll.availableHeight));
    }
    ScrollView {
        id: contentScroll
        objectName: "multicamScroll"
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumWidth: 0
        Layout.minimumHeight: 0
        contentWidth: availableWidth
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ColumnLayout {
            id: bodyColumn
            width: contentScroll.availableWidth
            height: implicitHeight
            spacing: 6

    // -- selecao da fonte ------------------------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        ComboBox {
            id: seletor
            Layout.minimumWidth: 0
            Layout.preferredWidth: 0
            objectName: "multicamSourceChooser"
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeight
            model: multi.controller ? multi.controller.sources : []
            textRole: "name"
            currentIndex: {
                var lista = multi.controller ? (multi.controller.sources || []) : [];
                for (var i = 0; i < lista.length; i++) {
                    if (lista[i].multicamId === multi.controller.sourceId)
                        return i;
                }
                return -1;
            }
            displayText: currentIndex >= 0 ? currentText : "Escolher fonte…"
            onActivated: {
                var lista = multi.controller.sources || [];
                if (currentIndex >= 0 && currentIndex < lista.length)
                    multi.controller.selectSource(lista[currentIndex].multicamId);
            }
        }
        PvsButton {
            id: btAtualiza
            text: "⟳"
            small: true
            ToolTip.text: "Recarregar fontes"
            ToolTip.visible: btAtualiza.hovered
            onClicked: multi.controller.refresh()
        }
    }

    Flow {
        Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredWidth:0;spacing:6
        PvsButton {objectName:"multicamCreate";text:"Nova fonte";small:true;enabled:!multi.controller.busy;onClicked:createDialog.begin()}
        PvsButton {objectName:"multicamSettings";text:"Sincronização / áudio";small:true;enabled:multi.controller.sourceId!=="" && !multi.controller.busy;onClicked:settingsDialog.openForSource()}
    }

    // -- camera view (157/161): previa ao vivo do angulo ativo -----------
    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 100
        Layout.preferredHeight: Math.max(100,Math.min(280,multi.height*.4))
        radius: Theme.radiusSm
        clip: true
        color: Theme.stage
        visible: multi.controller !== null && multi.controller.activeAngleId !== ""

        VideoOutput {
            id: voMulti
            visible: multi.transport.frameVisible
            anchors.fill: parent
            anchors.margins: 2
            fillMode: VideoOutput.PreserveAspectFit
        }
        Label {
            anchors.centerIn: parent
            visible: !multi.transport.frameVisible
            text: multi.transport.busy ? "Carregando ângulo…" : (multi.anguloAtivo() ? "Sem imagem neste tempo sincronizado" : "Escolha um ângulo")
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
    }

    MediaPlayer {
        Component.onCompleted: playerController.observeDecoderPlayer(this)
        id: mpMulti
        objectName: "multicamMediaPlayer"
        audioOutput: AudioOutput {}
        videoOutput: voMulti

    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        visible: multi.controller !== null && multi.controller.activeAngleId !== ""
        PvsButton {
            id: btMultiPlay
            objectName: "multicamPlayPause"
            text: multi.transport.playing ? "Pausar" : "Reproduzir"
            small: true
            variant: "primary"
            enabled: multi.transport.available
            onClicked: multi.transport.toggle()
        }
        PvsButton {
            id: btMultiStop
            text: "⏹"
            small: true
            enabled: multi.transport.available
            ToolTip.text: "Parar"
            ToolTip.visible: btMultiStop.hovered
            onClicked: multi.transport.stop()
        }
        Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: multi.fmt(multi.transport.position) + " / " + multi.fmt(multi.transport.duration) + " · " + multi.transport.label + " · " + multi.nomeAtivo()
            color: Theme.marker
            font.pixelSize: Theme.fontSm
            elide: Text.ElideRight
        }
    }

    PvsSlider {
        objectName: "multicamSeek"
        Layout.fillWidth: true
        from: 0; to: Math.max(.001,multi.transport.duration)
        value: multi.transport.position
        enabled: multi.transport.available
        onMoved: multi.transport.seek(value)
        Accessible.name: "Tempo sincronizado multicam"
    }
    ComboBox {
        id: audioTrack
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        objectName: "multicamAudioTrack"
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.controlHeight
        model: multi.audioStreams
        textRole: "label"
        currentIndex: multi.audioStreams.findIndex(row => row.ordinal === multi.selectedAudioStream)
        displayText: currentIndex >= 0 ? currentText : "Sem áudio"
        enabled: multi.audioStreams.length > 0
        onActivated: multi.selectAudio(currentIndex)
    }

    // -- grade de angulos -------------------------------------------------
    Label {
        Layout.fillWidth: true
        visible: multi.controller !== null && multi.controller.angles.length === 0
        text: "Use Nova fonte com dois ou mais vídeos da biblioteca."
        color: Theme.muted
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
    }

    Flow {
        Layout.fillWidth: true
        spacing: 6
        visible: multi.controller !== null && multi.controller.angles.length > 0
        Repeater {
            model: multi.controller ? multi.controller.angles : []
            delegate: PvsButton {
                required property int index
                required property var modelData
                objectName: "multicamAngle_" + index
                small: true
                checkable: true
                checked: modelData.angleId === multi.controller.activeAngleId
                text: "A" + (index + 1)
                ToolTip.text: modelData.name + " (tecla " + (index + 1) + ")"
                ToolTip.visible: hovered
                onClicked: multi.controller.activateAngle(modelData.angleId)
            }
        }
    }

    // -- gravacao de cortes -----------------------------------------------
    Flow {
        Layout.fillWidth:true;spacing:6
        PvsButton {
            objectName:"multicamLiveRecord"
            text:multi.controller.live.active ? "Encerrar tomada" : "Gravar trocas ao vivo"
            variant:multi.controller.live.active ? "primary" : "secondary"
            small:true
            enabled:multi.controller.live.active || (multi.transport.frameVisible && !multi.transport.busy && !multi.controller.busy)
            onClicked:multi.controller.live.active ? multi.controller.live.stop() : multi.controller.live.start()
        }
        Label {
            height:Theme.controlHeight;verticalAlignment:Text.AlignVCenter
            text:multi.controller.live.active ? (multi.controller.live.busy ? "Aguardando quadro da câmera…" : "Gravando trocas · K encerra") : "Fila salva no projeto"
            color:multi.controller.live.active ? Theme.red : Theme.muted
        }
        PvsButton {objectName:"multicamRevalidate";text:"Revalidar fila";small:true;enabled:multi.controller.cuts.length>0 && !multi.controller.live.active;onClicked:multi.controller.revalidateCuts()}
    }
    Flow {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredWidth: 0
        spacing: 6
        visible: multi.controller !== null && multi.controller.sourceId !== ""
        Label {
            height: spinDur.height
            verticalAlignment: Text.AlignVCenter
            text: "Duração"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        SpinBox {
            id: spinDur
            objectName: "multicamCutDuration"
            from: 5
            to: 60000
            stepSize: 10
            value: Math.round(multi.cutDuration*100)
            textFromValue:function(value,locale) {return Number(value/100).toLocaleString(locale,'f',2);}
            valueFromText:function(text,locale) {return Math.round(Number.fromLocaleString(locale,text)*100);}
            validator:DoubleValidator {bottom:.05;top:600;decimals:2}
            editable: true
            onValueModified: multi.cutDuration = value/100
        }
        PvsButton {
            id: btGrava
            text: "Gravar corte"
            small: true
            variant: "primary"
            enabled: multi.controller.activeAngleId !== "" && !multi.controller.live.active
            ToolTip.text: "Registra o trecho e avança para o próximo"
            ToolTip.visible: btGrava.hovered
            onClicked: multi.controller.recordCut(multi.cutDuration)
        }
        PvsButton {
            id: btDesfaz
            text: "Desfazer"
            small: true
            variant: "ghost"
            enabled: multi.controller.cuts.length > 0 && !multi.controller.live.active
            ToolTip.text: "Remove o último corte"
            ToolTip.visible: btDesfaz.hovered
            onClicked: multi.controller.removeLastCut()
        }
        PvsButton {
            id: btLimpa
            text: "Limpar"
            small: true
            variant: "ghost"
            enabled: multi.controller.cuts.length > 0 && !multi.controller.live.active
            onClicked: multi.controller.clearCuts()
        }
    }

    // Lista de cortes gravados.
    ListView {
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(140, contentHeight)
        Layout.minimumHeight: 40
        clip: true
        visible: multi.controller !== null && multi.controller.cuts.length > 0
        model: multi.controller ? multi.controller.cuts : []
        delegate: Rectangle {
            required property int index
            required property var modelData
            width: ListView.view.width
            height: 30
            color: index % 2 === 0 ? Theme.surface2 : "transparent"
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 6
                anchors.rightMargin: 6
                spacing: 6
                Label {
                    text: (index + 1) + ". A" + (multi.indiceDoAngulo(modelData.angleId) + 1)
                    color: Theme.text
                    font.pixelSize: Theme.fontSm
                }
                Label {
                    Layout.fillWidth: true
                    text: multi.fmt(modelData.start) + " → "
                          + multi.fmt(modelData.start + modelData.duration)
                    color: Theme.muted
                    font.pixelSize: Theme.fontSm
                }
                PvsButton {
                    objectName:"multicamEditCut_"+index
                    text:"Ajustar";small:true
                    enabled:!multi.controller.live.active
                    onClicked:cutDialog.begin(index)
                }
            }
        }
    }

    Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:"Aplicar no cursor "+multi.fmt(multi.timeline.playhead)+" · áudio: "+({follow:"acompanha câmera",master:"mestre",none:"sem áudio"}[multi.controller.currentSource.audioMode || "follow"])}
    RowLayout {
        Layout.fillWidth:true
        ComboBox {
            id:targetVideo;objectName:"multicamVideoTarget"
            Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredWidth:0
            model:multi.videoTracks;textRole:"name"
            currentIndex:multi.videoTracks.findIndex(t => t.trackId===multi.chosenVideoTrack)
            onActivated:multi.videoTrackId=model[currentIndex].trackId
        }
        ComboBox {
            id:targetAudio;objectName:"multicamAudioTarget"
            Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredWidth:0
            visible:multi.controller.currentSource.audioMode==="master"
            model:multi.audioTracks;textRole:"name"
            currentIndex:multi.audioTracks.findIndex(t => t.trackId===multi.chosenAudioTrack)
            onActivated:multi.audioTrackId=model[currentIndex].trackId
        }
    }
    PvsButton {
        id: btAplica
        objectName: "multicamApplyCuts"
        Layout.fillWidth: true
        text: multi.controller !== null && multi.controller.busy
              ? "Aplicando…"
              : "Aplicar na timeline"
        variant: "primary"
        enabled: multi.controller !== null
                 && multi.controller.cuts.length > 0
                 && !multi.controller.busy
        onClicked: multi.controller.applyCutsAt(multi.timeline.playhead,multi.chosenVideoTrack,multi.chosenAudioTrack)
    }

    Label {
        Layout.fillWidth: true
        visible: multi.controller !== null && multi.controller.lastError !== ""
        text: multi.controller ? multi.controller.lastError : ""
        color: Theme.red
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
    }
        }
    }
}
