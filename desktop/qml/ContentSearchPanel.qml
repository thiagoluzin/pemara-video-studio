import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var controller
    required property var media
    property bool expanded: false
    function start(rebuild) {
        var asset = scope.model[scope.currentIndex];
        panel.controller.startIndex(asset && asset.assetId ? [asset.assetId] : [],
            {speech:speech.checked,sounds:sounds.checked,speakers:speakers.checked,
             scenes:scenes.checked,ocr:ocr.checked,audioStream:stream.value-1,sampleSeconds:interval.value}, rebuild);
    }
    Layout.fillWidth: true
    spacing: 4
    PvsButton {
        objectName: "contentSearchToggle"
        text: panel.expanded ? "▾ Busca por conteúdo" : "▸ Busca por conteúdo"
        small: true
        onClicked: panel.expanded = !panel.expanded
    }
    ScrollView {
        visible: panel.expanded
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(440, controls.implicitHeight)
        clip: true
        ColumnLayout {
        id: controls
        width: parent.width
        Label { text: "Análise local por intervalos. Resultados de IA são estimativas."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        ComboBox {
            id: scope; Layout.fillWidth: true
            textRole: "name"; model: [{assetId:"",name:"Toda a biblioteca"}].concat(panel.media.assets || [])
        }
        RowLayout {
            Layout.fillWidth: true
            CheckBox { id: speech; text: "Falas"; checked: true }
            CheckBox { id: sounds; text: "Sons"; checked: true }
            CheckBox { id: speakers; text: "Pessoas"; checked: true }
        }
        RowLayout {
            CheckBox { id: scenes; text: "Cenas"; checked: true }
            CheckBox { id: ocr; text: "Texto na imagem"; checked: true }
        }
        RowLayout {
            Label { text: "Faixa de áudio"; color: Theme.muted }
            SpinBox { id: stream; from: 1; to: 256; value: 1 }
            Label { text: "Quadro a cada (s)"; color: Theme.muted }
            SpinBox { id: interval; from: 2; to: 60; value: 10 }
        }
        RowLayout {
            PvsButton { objectName: "contentIndexStart"; text: "Indexar / retomar"; small: true; enabled: !panel.controller.busy && panel.media.projectId !== ""; onClicked: panel.start(false) }
            PvsButton { text: "Reconstruir"; small: true; enabled: !panel.controller.busy; onClicked: panel.start(true) }
        }
        RowLayout {
            PvsButton { text: panel.controller.status === "paused" ? "Continuar" : "Pausar"; small:true; enabled:panel.controller.busy; onClicked:panel.controller.pause(panel.controller.status !== "paused") }
            PvsButton { text:"Cancelar"; small:true; enabled:panel.controller.busy; onClicked:panel.controller.cancel() }
            PvsButton { text:"Limpar órfãos"; small:true; enabled:!panel.controller.busy; onClicked:panel.controller.cleanOrphans() }
        }
        ProgressBar { visible:panel.controller.busy; Layout.fillWidth:true; from:0;to:100;value:panel.controller.progress }
        Label { objectName: "contentIndexStatus"; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; text: "Índice: " + panel.controller.indexSummary }
        Label { text:panel.controller.message; wrapMode:Text.Wrap; Layout.fillWidth:true; color:Theme.muted }
        TextField { id: query; objectName:"contentQuery"; Layout.fillWidth:true; placeholderText:"Frase, som, objeto ou nome de pessoa"; onAccepted:panel.controller.searchSemantic(text,kind.model[kind.currentIndex].key,semantic.checked) }
        RowLayout {
            CheckBox { id: semantic; objectName:"contentSemantic"; text:"Semântica (paráfrases)"; checked: false; ToolTip.visible: semantic.hovered; ToolTip.text:"Usa o modelo local para entender a consulta e achar paráfrases. A busca literal continua." }
        }
        RowLayout {
            ComboBox { id: kind; textRole:"name"; model:[{key:"all",name:"Tudo"},{key:"speech",name:"Falas"},{key:"sound",name:"Sons"},{key:"scene",name:"Cenas"},{key:"ocr",name:"Texto na imagem"},{key:"speaker",name:"Pessoas"}] }
            PvsButton { objectName:"contentSearchRun"; text:"Buscar"; small:true; onClicked:panel.controller.searchSemantic(query.text,kind.model[kind.currentIndex].key,semantic.checked) }
            PvsButton { objectName:"contentSearchMore"; text:"Mais"; small:true; enabled:panel.controller.results.length>0; onClicked:panel.controller.more() }
        }
        RowLayout {
            visible: panel.controller.searching
            Label { text: "Buscando paráfrases… Resultados literais já disponíveis."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
            PvsButton { objectName: "contentSearchCancel"; text: "Cancelar busca"; small: true; onClicked: panel.controller.cancelSearch() }
        }
        Label {
            objectName: "contentEmptyState"; Layout.fillWidth:true; wrapMode:Text.Wrap; color:Theme.muted
            visible:panel.controller.results.length==0 && panel.controller.emptyState!=""
            text:panel.controller.emptyState
        }
        ListView {
            objectName: "contentResults"; Layout.fillWidth:true; Layout.preferredHeight:Math.min(230,contentHeight); clip:true
            model:panel.controller.results
            ScrollBar.vertical:ScrollBar { }
            delegate:ColumnLayout {
                id: resultDelegate
                required property var modelData
                required property int index
                property bool thumbnailActive:false
                readonly property var preview: {
                    var revision = panel.controller.thumbnailRevision;
                    return panel.controller.thumbnailForResult(index);
                }
                onPreviewChanged: {
                    if (!preview.state || preview.state === "idle")
                        Qt.callLater(function() { if (resultDelegate && resultDelegate.thumbnailActive) panel.controller.requestThumbnail(resultDelegate.index); });
                }
                Component.onCompleted: { thumbnailActive=true;panel.controller.requestThumbnail(index); }
                Component.onDestruction: thumbnailActive=false
                width:ListView.view.width
                RowLayout {
                    Layout.fillWidth:true
                    Rectangle {
                        Layout.preferredWidth:96;Layout.preferredHeight:58
                        color:Theme.surface;clip:true
                        Image {
                            objectName:"contentThumbnail_"+resultDelegate.index
                            anchors.fill:parent;fillMode:Image.PreserveAspectFit
                            source:resultDelegate.preview.url || ""
                            asynchronous:true;cache:false
                            Accessible.name:"Quadro de "+modelData.name+" em "+Number(modelData.start).toFixed(2)+" segundos"
                        }
                        Label {
                            anchors.centerIn:parent;width:parent.width-8;horizontalAlignment:Text.AlignHCenter
                            font.pixelSize:Theme.fontXs;wrapMode:Text.Wrap;color:Theme.muted
                            visible:resultDelegate.preview.state!=="ready"
                            text:resultDelegate.preview.state==="unavailable"?"Sem imagem":resultDelegate.preview.state==="error"?"Imagem indisponível":"Carregando…"
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth:true
                        Label { Layout.fillWidth:true; text:modelData.name+" · "+Number(modelData.start).toFixed(2)+"–"+Number(modelData.end).toFixed(2)+" s"; elide:Text.ElideRight; color:Theme.muted }
                        Label {
                            objectName:"contentResultOrigin_"+resultDelegate.index
                            Layout.fillWidth:true; wrapMode:Text.Wrap; font.pixelSize:Theme.fontXs; color:Theme.muted
                            text:(modelData.origin || modelData.kind)+(modelData.match==="semantica"?" · paráfrase":modelData.match==="similar"?" · similar":" · literal")+(modelData.uncertaintyLabel ? " · "+modelData.uncertaintyLabel : "")
                        }
                        Label { Layout.fillWidth:true; text:modelData.text; maximumLineCount:3; wrapMode:Text.Wrap; color:Theme.text }
                        Label {
                            objectName:"contentResultAlternatives_"+resultDelegate.index
                            visible:Boolean(modelData.alternatives && modelData.alternatives.length>0)
                            Layout.fillWidth:true; wrapMode:Text.Wrap; font.pixelSize:Theme.fontXs; color:Theme.muted
                            text:modelData.alternatives && modelData.alternatives.length>0 ? "Alternativas: "+modelData.alternatives.join(", ") : ""
                        }
                    }
                }
                RowLayout {
                    PvsButton { text:"Abrir trecho"; small:true; onClicked:panel.controller.openResult(index) }
                    PvsButton { visible:modelData.kind==="scene"; text:"Cenas parecidas"; small:true; onClicked:panel.controller.similar(modelData.assetId,modelData.start) }
                }
                RowLayout {
                    visible:modelData.kind==="speaker"
                    TextField { id: person; Layout.fillWidth:true; text:modelData.text; placeholderText:"Corrigir pessoa" }
                    PvsButton { text:"Salvar"; small:true; onClicked:panel.controller.correctSpeaker(index,person.text) }
                }
            }
        }
        }
    }
}

