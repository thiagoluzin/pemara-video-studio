import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var timeline
    required property var clip
    readonly property string clipId: clip ? clip.clipId : ""
    readonly property var track: {
        var rows=timeline.tracks;
        for(var i=0;i<rows.length;i++)if(clip && rows[i].trackId===clip.trackId)return rows[i];
        return {};
    }
    readonly property var matte: track.trackMatte || ({})
    readonly property var sources: { var revision=timeline.revision; return timeline.matteSources(track.trackId || ""); }
    visible: clip && clip.track==="video"
    Layout.fillWidth: true
    function applyMatte(source,mode,invert,show) { timeline.setTrackMatte(track.trackId,source,mode,invert,show); }
    Label { text:"Máscara e chroma key";color:Theme.text;font.bold:true }
    Repeater {
        model:[{key:"visualTransform",label:"Transformar/recortar"},{key:"mask",label:"Máscara"},{key:"chromaKey",label:"Chroma key"}]
        delegate:ColumnLayout {
            id:group
            required property var modelData
            readonly property string key:modelData.key
            readonly property var cfg:panel.clip ? (panel.clip[key] || {}) : ({})
            readonly property bool exists:Object.keys(cfg).length>0
            Layout.fillWidth:true
            RowLayout {
                Layout.fillWidth:true
                CheckBox { objectName:"visualEnable_"+group.key;text:group.modelData.label;checked:group.exists && group.cfg.enabled!==false;onToggled:panel.timeline.setClipVisual(panel.clipId,group.key,"enabled",checked) }
                PvsButton { objectName:"visualRemove_"+group.key;text:"Remover";small:true;enabled:group.exists;onClicked:panel.timeline.clearClipVisual(panel.clipId,group.key) }
            }
            ColumnLayout {
                visible:group.exists
                Layout.fillWidth:true
                ComboBox {
                    objectName:group.key==="mask"?"visualShape":""
                    visible:group.key==="mask"
                    Layout.fillWidth:true
                    model:["rectangle","ellipse","pen","freehand"]
                    currentIndex:Math.max(0,model.indexOf(group.cfg.shape || "rectangle"))
                    displayText:["Retângulo","Elipse","Polígono","Mão livre (vértices)"][currentIndex]
                    onActivated:panel.timeline.setClipVisual(panel.clipId,"mask","shape",currentText)
                }
                CheckBox { objectName:group.key==="mask"?"visualInvert":"";visible:group.key==="mask";text:"Inverter máscara";checked:!!group.cfg.invert;onToggled:panel.timeline.setClipVisual(panel.clipId,"mask","invert",checked) }
                TextField {
                    objectName:group.key==="mask"?"visualPoints":""
                    visible:group.key==="mask" && (group.cfg.shape==="pen" || group.cfg.shape==="freehand")
                    Layout.fillWidth:true
                    placeholderText:"Vértices x,y; x,y; x,y"
                    text:(group.cfg.points || []).map(function(p){return p[0]+","+p[1];}).join("; ")
                    onEditingFinished:panel.timeline.setClipVisual(panel.clipId,"mask","points",text)
                }
                RowLayout {
                    visible:group.key==="chromaKey"
                    Layout.fillWidth:true
                    ComboBox { objectName:group.key==="chromaKey"?"visualChromaPreset":"";model:["green","blue","custom"];currentIndex:Math.max(0,model.indexOf(group.cfg.preset || "green"));displayText:["Verde","Azul","Personalizado"][currentIndex];onActivated:panel.timeline.setClipVisual(panel.clipId,"chromaKey","preset",currentText) }
                    ComboBox { objectName:group.key==="chromaKey"?"visualChromaEngine":"";model:["rgb","yuv","luma","ultra"];currentIndex:Math.max(0,model.indexOf(group.cfg.engine || "rgb"));onActivated:panel.timeline.setClipVisual(panel.clipId,"chromaKey","engine",currentText) }
                }
                TextField { objectName:group.key==="chromaKey"?"visualChromaColor":"";visible:group.key==="chromaKey";text:(group.cfg.color || "0x00FF00").replace("0x","#");placeholderText:"#RRGGBB";onEditingFinished:panel.timeline.setClipVisual(panel.clipId,"chromaKey","color",text) }
                CheckBox { objectName:group.key==="chromaKey"?"visualChromaSpill":"";visible:group.key==="chromaKey";text:"Reduzir vazamento de cor";checked:!!group.cfg.suppress;onToggled:panel.timeline.setClipVisual(panel.clipId,"chromaKey","suppress",checked) }
                Repeater {
                    model:{ var revision=panel.timeline.revision; return panel.timeline.visualParameterSpecs(group.key); }
                    delegate:ColumnLayout {
                        id:parameter
                        required property var modelData
                        Layout.fillWidth:true
                        Label { text:parameter.modelData.label+": "+Number(group.cfg[parameter.modelData.key] || 0).toFixed(parameter.modelData.step<1?3:0);color:Theme.muted }
                        EditGestureSlider { objectName:"visualParam_"+group.key+"_"+parameter.modelData.key;Layout.fillWidth:true;from:parameter.modelData.min;to:parameter.modelData.max;stepSize:parameter.modelData.step;value:group.cfg[parameter.modelData.key] || 0;gestureController:panel.timeline;gestureKey:"visual:"+panel.clipId+":"+group.key+":"+parameter.modelData.key;onMoved:panel.timeline.setClipVisual(panel.clipId,group.key,parameter.modelData.key,value) }
                    }
                }
            }
        }
    }
    MaskTrackingPanel { timeline: panel.timeline }
    Label { text:"Track matte da faixa";color:Theme.text;font.bold:true }
    Label { text:"Aplica-se a todos os clipes desta faixa. Matte vazio oculta a imagem; invertido, revela. A fonte só aparece no resultado se uma referência marcar Exibir fonte.";color:Theme.muted;wrapMode:Text.WordWrap;Layout.fillWidth:true }
    ComboBox {
        objectName:"visualMatteSource";Layout.fillWidth:true;model:panel.sources;textRole:"name"
        currentIndex:{for(var i=0;i<panel.sources.length;i++)if(panel.sources[i].trackId===(panel.matte.sourceTrackId || ""))return i;return 0;}
        onActivated:panel.applyMatte(model[currentIndex].trackId,panel.matte.mode || "alpha",!!panel.matte.invert,!!panel.matte.showSource)
    }
    RowLayout {
        visible:!!panel.matte.sourceTrackId
        ComboBox { objectName:"visualMatteMode";model:["alpha","luma"];displayText:currentIndex===0?"Alfa":"Luma";currentIndex:panel.matte.mode==="luma"?1:0;onActivated:panel.applyMatte(panel.matte.sourceTrackId,currentText,!!panel.matte.invert,!!panel.matte.showSource) }
        CheckBox { objectName:"visualMatteInvert";text:"Inverter";checked:!!panel.matte.invert;onToggled:panel.applyMatte(panel.matte.sourceTrackId,panel.matte.mode,checked,!!panel.matte.showSource) }
        CheckBox { objectName:"visualMatteShow";text:"Exibir fonte";checked:!!panel.matte.showSource;onToggled:panel.applyMatte(panel.matte.sourceTrackId,panel.matte.mode,!!panel.matte.invert,checked) }
    }
}
