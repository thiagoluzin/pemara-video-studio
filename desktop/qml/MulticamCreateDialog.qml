import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id:create
    required property var controller
    required property var media
    property var candidates: []
    title:"Nova fonte multicam"
    modal:true
    width:Math.min(820,parent ? parent.width-32 : 820)
    height:Math.min(620,parent ? parent.height-32 : 620)
    onClosed: {if (controller.busy) controller.cancelCreation();}
    function begin() {
        candidates=JSON.parse(JSON.stringify((media.assets || []).filter(a => a.kind==="video")));
        open();
    }
    function submit() {
        var ids=[],points={};
        for (var i=0;i<rows.count;i++) {
            var row=rows.itemAt(i);
            if (row.selected) {ids.push(candidates[i].assetId);points[candidates[i].assetId]=row.point;}
        }
        controller.createMulticamAsync(ids,name.text,["inpoint","outpoint","marker","timecode","audio"][method.currentIndex],points);
    }
    Connections {target:create.controller;function onCreationFinished(ok) {if (ok) create.close();}}
    contentItem:ColumnLayout {
        spacing:8
        TextField {id:name;objectName:"multicamCreateName";Layout.fillWidth:true;placeholderText:"Nome da fonte";enabled:!create.controller.busy}
        ComboBox {
            id:method;objectName:"multicamCreateSync";Layout.fillWidth:true
            model:["Alinhar inícios","Alinhar finais","Marcador comum (segundos da câmera)","Timecode inicial informado (segundos)","Correlacionar áudio (até 120 s)"]
            enabled:!create.controller.busy
        }
        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:"Escolha de 2 a 16 vídeos. Marcador é o instante do mesmo evento em cada câmera; timecode é o horário inicial de cada gravação."}
        ScrollView {
            id:scroll
            Layout.fillWidth:true;Layout.fillHeight:true;contentWidth:availableWidth;clip:true
            ColumnLayout {
                width:scroll.availableWidth
                Repeater {
                    id:rows;model:create.candidates
                    delegate:RowLayout {
                        required property var modelData
                        required property int index
                        Layout.fillWidth:true
                        property alias selected:choice.checked
                        property real point:Number(pointInput.text.replace(",","."))
                        CheckBox {
                            id:choice;objectName:"multicamCreateCamera_"+index
                            Layout.fillWidth:true;Layout.minimumWidth:0
                            text:modelData.name;enabled:!create.controller.busy
                            contentItem:Label {text:choice.text;elide:Text.ElideRight;leftPadding:choice.indicator.width+choice.spacing;verticalAlignment:Text.AlignVCenter}
                        }
                        TextField {
                            id:pointInput;objectName:"multicamCreatePoint_"+index
                            visible:method.currentIndex===2 || method.currentIndex===3
                            Layout.preferredWidth:130;text:"0";selectByMouse:true
                            enabled:!create.controller.busy
                        }
                    }
                }
            }
        }
        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:create.controller.busy ? "Sincronizando…" : (create.controller.lastError || "");color:create.controller.busy ? Theme.text : Theme.red}
    }
    footer:DialogButtonBox {
        PvsButton {text:create.controller.busy ? "Cancelar sincronização" : "Cancelar";onClicked:{if (create.controller.busy) create.controller.cancelCreation();else create.close();}}
        PvsButton {objectName:"multicamCreateSubmit";text:"Criar";variant:"primary";enabled:!create.controller.busy;onClicked:create.submit()}
    }
}
