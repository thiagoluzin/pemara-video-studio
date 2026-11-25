import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScrollView {
    id: panel
    required property var timeline
    clip: true
    function indexOfBus(id) {
        var buses = panel.timeline.mixBuses;
        for (var i=0;i<buses.length;i++) if (buses[i].id === id) return i;
        return 0;
    }
    function spec(type) {
        var catalog=panel.timeline.audioEffectCatalog;
        for (var i=0;i<catalog.length;i++) if (catalog[i].id===type) return catalog[i];
        return {label:type,params:[]};
    }
    ColumnLayout {
        width: panel.availableWidth
        spacing: 10
        Label { text: "Mixagem"; color: Theme.text; font.bold: true }
        Label { text: "Buses são globais ao projeto. Faixas pertencem à sequência aberta. O medidor do Programa mostra o mix decodificado antes do volume de escuta."; color: Theme.muted; wrapMode: Text.WordWrap; Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            TextField { id: busName; objectName: "mixBusName"; placeholderText: "Novo bus"; Layout.fillWidth: true; maximumLength: 40 }
            ComboBox { id: busKind; objectName: "mixBusKind"; model: ["voice","music","sfx"]; Layout.preferredWidth: 90 }
            PvsButton { objectName: "mixBusCreate"; text: "Criar"; small: true; enabled: busName.text.trim()!==""; onClicked: if(panel.timeline.createMixBus(busName.text,busKind.currentText)) busName.text=""; }
        }
        Label { text: "Faixas"; color: Theme.text; font.bold: true }
        Repeater {
            model: panel.timeline.mixTracks
            delegate: ColumnLayout {
                id: track
                required property var modelData
                Layout.fillWidth: true
                visible: ["video","voice","music","sfx"].indexOf(modelData.kind)>=0
                Label { text: track.modelData.name || track.modelData.trackId; color: Theme.text }
                RowLayout {
                    Layout.fillWidth: true
                    PvsButton { objectName: "mixTrackMute_"+track.modelData.trackId; text: "M"; small:true; checkable:true; checked:!!track.modelData.muted; onClicked: panel.timeline.toggleTrackMuted(track.modelData.trackId) }
                    PvsButton { objectName: "mixTrackSolo_"+track.modelData.trackId; text: "S"; small:true; checkable:true; checked:!!track.modelData.solo; onClicked: panel.timeline.toggleTrackSolo(track.modelData.trackId) }
                    ComboBox {
                        objectName: "mixTrackRoute_"+track.modelData.trackId
                        Layout.fillWidth: true
                        model: panel.timeline.mixBuses; textRole: "name"
                        currentIndex: panel.indexOfBus(track.modelData.mixDestination)
                        onActivated: panel.timeline.routeMixTrack(track.modelData.trackId, model[currentIndex].id)
                    }
                }
                Label { text: "Ganho ×"+(track.modelData.volume===undefined ? 1 : track.modelData.volume).toFixed(2); color: Theme.muted }
                EditGestureSlider { objectName:"mixTrackVolume_"+track.modelData.trackId; Layout.fillWidth:true; from:0;to:4;stepSize:.01;value:track.modelData.volume===undefined?1:track.modelData.volume;gestureController:panel.timeline;gestureKey:"track-volume:"+track.modelData.trackId;onMoved:panel.timeline.setTrackVolume(track.modelData.trackId,value) }
                Label { text: "Pan "+(track.modelData.pan || 0).toFixed(2); color: Theme.muted }
                EditGestureSlider { objectName:"mixTrackPan_"+track.modelData.trackId;Layout.fillWidth:true;from:-1;to:1;stepSize:.01;value:track.modelData.pan||0;gestureController:panel.timeline;gestureKey:"track-pan:"+track.modelData.trackId;onMoved:panel.timeline.setTrackPan(track.modelData.trackId,value) }
            }
        }
        Label { text: "Buses e Master"; color: Theme.text; font.bold: true }
        Repeater {
            model: panel.timeline.mixBuses
            delegate: ColumnLayout {
                id: bus
                required property var modelData
                Layout.fillWidth: true
                TextField { objectName:"mixBusLabel_"+bus.modelData.id; Layout.fillWidth:true;text:bus.modelData.name;maximumLength:40;onEditingFinished:if(text!==bus.modelData.name)panel.timeline.setMixBus(bus.modelData.id,"name",text) }
                RowLayout {
                    Layout.fillWidth: true
                    PvsButton { objectName:"mixBusMute_"+bus.modelData.id;text:"M";small:true;checkable:true;checked:!!bus.modelData.muted;onClicked:panel.timeline.setMixBus(bus.modelData.id,"muted",checked) }
                    PvsButton { objectName:"mixBusSolo_"+bus.modelData.id;text:"S";small:true;checkable:true;enabled:bus.modelData.id!=="master";checked:!!bus.modelData.solo;onClicked:panel.timeline.setMixBus(bus.modelData.id,"solo",checked) }
                    ComboBox { objectName:"mixBusOutput_"+bus.modelData.id;Layout.fillWidth:true;model:panel.timeline.mixBuses;textRole:"name";currentIndex:panel.indexOfBus(bus.modelData.output||"master");enabled:bus.modelData.id!=="master";onActivated:panel.timeline.setMixBus(bus.modelData.id,"output",model[currentIndex].id) }
                    PvsButton { objectName:"mixBusRemove_"+bus.modelData.id;text:"Remover";small:true;enabled:bus.modelData.id!=="master";ToolTip.text:"Rotas deste bus voltam ao padrão disponível em todas as sequências. Desfazer restaura as rotas.";ToolTip.visible:hovered;onClicked:panel.timeline.removeMixBus(bus.modelData.id) }
                }
                Label { text:"Ganho ×"+(bus.modelData.volume===undefined?1:bus.modelData.volume).toFixed(2);color:Theme.muted }
                EditGestureSlider { objectName:"mixBusVolume_"+bus.modelData.id;Layout.fillWidth:true;from:0;to:4;stepSize:.01;value:bus.modelData.volume===undefined?1:bus.modelData.volume;gestureController:panel.timeline;gestureKey:"mix:"+bus.modelData.id+":volume";onMoved:panel.timeline.setMixBus(bus.modelData.id,"volume",value) }
                Label { text:"Pan "+(bus.modelData.pan||0).toFixed(2);color:Theme.muted }
                EditGestureSlider { objectName:"mixBusPan_"+bus.modelData.id;Layout.fillWidth:true;from:-1;to:1;stepSize:.01;value:bus.modelData.pan||0;gestureController:panel.timeline;gestureKey:"mix:"+bus.modelData.id+":pan";onMoved:panel.timeline.setMixBus(bus.modelData.id,"pan",value) }
                Repeater {
                    model: bus.modelData.effects || []
                    delegate: ColumnLayout {
                        id: effect
                        required property var modelData
                        required property int index
                        Layout.fillWidth:true
                        RowLayout {
                            Layout.fillWidth:true
                            PvsButton { objectName:"mixFxEnable_"+bus.modelData.id+"_"+effect.modelData.id;text:checked?"Ligado":"Desligado";small:true;checkable:true;checked:effect.modelData.enabled!==false;onClicked:panel.timeline.editMixEffect(bus.modelData.id,effect.modelData.id,"enabled",checked) }
                            Label { text:panel.spec(effect.modelData.type).label;Layout.fillWidth:true;color:Theme.text }
                            PvsButton { objectName:"mixFxUp_"+bus.modelData.id+"_"+effect.modelData.id;text:"▲";small:true;enabled:effect.index>0;onClicked:panel.timeline.editMixEffect(bus.modelData.id,effect.modelData.id,"move",-1) }
                            PvsButton { objectName:"mixFxDown_"+bus.modelData.id+"_"+effect.modelData.id;text:"▼";small:true;enabled:effect.index+1<bus.modelData.effects.length;onClicked:panel.timeline.editMixEffect(bus.modelData.id,effect.modelData.id,"move",1) }
                            PvsButton { objectName:"mixFxRemove_"+bus.modelData.id+"_"+effect.modelData.id;text:"✕";small:true;onClicked:panel.timeline.editMixEffect(bus.modelData.id,effect.modelData.id,"remove",true) }
                        }
                        Repeater {
                            model:panel.spec(effect.modelData.type).params
                            delegate:ColumnLayout {
                                id:parameter
                                required property var modelData
                                Layout.fillWidth:true
                                Label { text:parameter.modelData.label;color:Theme.muted }
                                EditGestureSlider { objectName:"mixFxParam_"+bus.modelData.id+"_"+effect.modelData.id+"_"+parameter.modelData.key;Layout.fillWidth:true;from:parameter.modelData.min;to:parameter.modelData.max;stepSize:parameter.modelData.step||.01;value:(effect.modelData.params||{})[parameter.modelData.key]===undefined?parameter.modelData.default:effect.modelData.params[parameter.modelData.key];enabled:effect.modelData.enabled!==false;gestureController:panel.timeline;gestureKey:"mix-fx:"+bus.modelData.id+":"+effect.modelData.id+":"+parameter.modelData.key;onMoved:panel.timeline.editMixEffect(bus.modelData.id,effect.modelData.id,parameter.modelData.key,value) }
                            }
                        }
                    }
                }
                ComboBox { objectName:"mixFxAdd_"+bus.modelData.id;Layout.fillWidth:true;model:[{id:"",label:"Adicionar efeito ao bus…"}].concat(panel.timeline.audioEffectCatalog);textRole:"label";enabled:(bus.modelData.effects||[]).length<panel.timeline.audioEffectLimit;onActivated:{if(currentIndex>0)panel.timeline.addMixEffect(bus.modelData.id,model[currentIndex].id);currentIndex=0;} }
            }
        }
    }
}
