import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: settings
    required property var controller
    required property var media
    property var snapshot: ({})
    property int revision: 0
    title: "Sincronização e áudio dos cortes"
    modal: true
    width: Math.min(860,parent ? parent.width-32 : 860)
    height: Math.min(620,parent ? parent.height-32 : 620)
    function openForSource() {
        snapshot=JSON.parse(JSON.stringify(controller.currentSource));revision=controller.sourceRevision();open();
    }
    function save() {
        var angles=[];
        for (var i=0;i<rows.count;i++) angles.push(rows.itemAt(i).changes());
        var master=(snapshot.angles || [])[masterCamera.currentIndex];
        var stream=masterStreams.currentIndex>=0 ? masterStreams.model[masterStreams.currentIndex].ordinal : 0;
        if (controller.saveSourceSettings(snapshot.multicamId,revision,{angles:angles,
                audioMode:["follow","master","none"][mode.currentIndex],
                masterAngleId:master ? master.angleId : "",masterAudioStream:stream})) close();
    }
    onOpened: {
        mode.currentIndex=Math.max(0,["follow","master","none"].indexOf(snapshot.audioMode || "follow"));
        masterCamera.currentIndex=Math.max(0,(snapshot.angles || []).findIndex(a => a.angleId===snapshot.masterAngleId));
        Qt.callLater(function() {masterStreams.currentIndex=Math.max(0,masterStreams.model.findIndex(a => a.ordinal===Number(snapshot.masterAudioStream || 0)));});
    }
    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: "Offsets e recortes usam segundos. A escuta do monitor mantém o áudio da câmera; o modo abaixo define o áudio levado à timeline."
            wrapMode: Text.Wrap
        }
        ScrollView {
            id: scroll
            Layout.fillWidth: true;Layout.fillHeight: true
            contentWidth: availableWidth;clip: true
            ColumnLayout {
                width: scroll.availableWidth;spacing: 12
                Repeater {
                    id: rows
                    model: settings.snapshot.angles || []
                    delegate: ColumnLayout {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        property var asset: (settings.media.assets || []).find(a => a.assetId===modelData.assetId) || ({})
                        function changes() { return {angleId:modelData.angleId,
                            offset:Number(offset.text.replace(",",".")),inPoint:Number(start.text.replace(",",".")),
                            outPoint:Number(end.text.replace(",",".")),audioStream:audio.model[audio.currentIndex].ordinal}; }
                        Label {Layout.fillWidth:true;text:modelData.name;elide:Text.ElideRight}
                        GridLayout {
                            Layout.fillWidth: true;columns:3
                            Label {text:"Offset"}
                            Label {text:"In da câmera"}
                            Label {text:"Out da câmera"}
                            TextField {
                                id: offset
                                objectName: "multicamOffset_"+index
                                Layout.fillWidth:true;Layout.minimumWidth:0
                                text:String(modelData.offset || 0);selectByMouse:true
                            }
                            TextField {id:start;Layout.fillWidth:true;Layout.minimumWidth:0;text:String(modelData.inPoint || 0);selectByMouse:true}
                            TextField {id:end;Layout.fillWidth:true;Layout.minimumWidth:0;text:String(modelData.outPoint || asset.duration || 0);selectByMouse:true}
                        }
                        ComboBox {
                            id:audio
                            objectName:"multicamSettingsAudio_"+index
                            Layout.fillWidth:true;Layout.minimumWidth:0
                            model:[{ordinal:-1,label:"Sem áudio nesta câmera"}].concat(asset.audioStreams || [])
                            textRole:"label"
                            currentIndex:Math.max(0,model.findIndex(a => a.ordinal===Number(modelData.audioStream===undefined ? 0 : modelData.audioStream)))
                        }
                    }
                }
            }
        }
        ComboBox {
            id:mode;objectName:"multicamAudioMode"
            Layout.fillWidth:true
            model:["Áudio acompanha cada câmera","Áudio mestre contínuo nos cortes","Sem áudio nos novos cortes"]
        }
        RowLayout {
            visible:mode.currentIndex===1
            Layout.fillWidth:true
            ComboBox {
                id:masterCamera;objectName:"multicamMasterCamera"
                Layout.fillWidth:true;Layout.minimumWidth:0
                model:settings.snapshot.angles || [];textRole:"name"
            }
            ComboBox {
                id:masterStreams;objectName:"multicamMasterStream"
                Layout.fillWidth:true;Layout.minimumWidth:0
                model: {
                    var camera=masterCamera.model[masterCamera.currentIndex];
                    var asset=camera ? (settings.media.assets || []).find(a => a.assetId===camera.assetId) : null;
                    return asset ? (asset.audioStreams || []) : [];
                }
                textRole:"label"
            }
        }
        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;color:Theme.red;text:settings.controller.lastError || ""}
    }
    footer:DialogButtonBox {
        standardButtons:DialogButtonBox.Cancel
        onRejected:settings.close()
        PvsButton {objectName:"multicamSettingsSave";text:"Salvar";variant:"primary";onClicked:settings.save()}
    }
}
