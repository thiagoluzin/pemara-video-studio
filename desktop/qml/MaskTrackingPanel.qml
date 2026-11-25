import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    objectName: "maskTrackingPanel"
    required property var timeline
    readonly property var ctl: timeline.maskTracking
    property bool expanded: false
    Layout.fillWidth: true
    PvsButton { text: panel.expanded ? "Ocultar máscara rastreada" : "Máscara rastreada"; onClicked: panel.expanded = !panel.expanded }
    ColumnLayout {
        visible: panel.expanded
        Layout.fillWidth: true
        Label { text: "Alvo na fonte · X/Y/largura/altura em %"; color: Theme.muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
        Flow {
            Layout.fillWidth: true
            spacing: 5
            TextField { id: rx; objectName: "maskTrackRoiX"; text: "20"; width: 64; Accessible.name: "X do alvo (%)" }
            TextField { id: ry; objectName: "maskTrackRoiY"; text: "20"; width: 64; Accessible.name: "Y do alvo (%)" }
            TextField { id: rw; objectName: "maskTrackRoiW"; text: "30"; width: 64; Accessible.name: "Largura do alvo (%)" }
            TextField { id: rh; objectName: "maskTrackRoiH"; text: "40"; width: 64; Accessible.name: "Altura do alvo (%)" }
            PvsButton { objectName: "maskTrackAnalyze"; text: "Seguir alvo"; enabled: !panel.ctl.busy; onClicked: panel.ctl.analyze(Number(rx.text.replace(",","."))/100,Number(ry.text.replace(",","."))/100,Number(rw.text.replace(",","."))/100,Number(rh.text.replace(",","."))/100) }
            PvsButton { objectName: "maskTrackAnalyzeAnchor"; text: "Seguir nos dois sentidos do playhead"; enabled: !panel.ctl.busy; onClicked: panel.ctl.analyzeFromPlayhead(Number(rx.text.replace(",","."))/100,Number(ry.text.replace(",","."))/100,Number(rw.text.replace(",","."))/100,Number(rh.text.replace(",","."))/100) }
            PvsButton { objectName: "maskTrackCancel"; text: "Cancelar"; enabled: panel.ctl.busy; onClicked: panel.ctl.cancel() }
            PvsButton { objectName: "maskTrackLoad"; text: "Editar aplicada"; enabled: !panel.ctl.busy; onClicked: panel.ctl.loadApplied() }
        }
        Label { objectName: "maskTrackMessage"; text: panel.ctl.message; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        ProgressBar { visible: panel.ctl.busy; from: 0; to: 100; value: panel.ctl.progress; Layout.fillWidth: true }
        ColumnLayout {
            visible: panel.ctl.ready
            Layout.fillWidth: true
            Label { text: panel.ctl.state.frames + " quadros · confiança " + Number(panel.ctl.state.confidence || 0).toFixed(2) + ". Referência: " + Number(panel.ctl.state.anchorTime || 0).toFixed(3) + " s na fonte · " + (panel.ctl.state.directions === "both" ? "dois sentidos" : "para frente") + ". Revise perdas de alvo antes de aplicar."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
            RowLayout {
                CheckBox { objectName: "maskTrackEnabled"; text: "Máscara ativa"; checked: panel.ctl.state.enabled !== false; onToggled: panel.ctl.setEnabled(checked) }
                ComboBox { objectName: "maskTrackShape"; model: ["rectangle","ellipse","pen","freehand"]; currentIndex: Math.max(0,model.indexOf((panel.ctl.state.mask || {}).shape || "rectangle")); displayText: ["Retângulo","Elipse","Polígono","Mão livre (vértices)"][currentIndex]; onActivated: panel.ctl.setMask("shape",currentText) }
            }
            CheckBox { objectName: "maskTrackInvert"; text: "Inverter"; checked: !!(panel.ctl.state.mask || {}).invert; onToggled: panel.ctl.setMask("invert",checked) }
            TextField { objectName: "maskTrackVertices"; Layout.fillWidth: true; visible: ["pen","freehand"].indexOf((panel.ctl.state.mask || {}).shape) >= 0; placeholderText: "Vértices em %: x,y; x,y; x,y"; text: ((panel.ctl.state.mask || {}).points || []).map(function(p){return p[0]*100+","+p[1]*100;}).join("; "); onEditingFinished: panel.ctl.setMask("points",text) }
            Repeater {
                model: [{key:"x",label:"X (%)"},{key:"y",label:"Y (%)"},{key:"w",label:"Largura (%)"},{key:"h",label:"Altura (%)"},{key:"opacity",label:"Opacidade (%)"},{key:"roundness",label:"Cantos arredondados (%)"},{key:"feather",label:"Borda suave (% da menor dimensão)"},{key:"expansion",label:"Expansão (% da menor dimensão)"}]
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Label { text: modelData.label; color: Theme.muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    TextField { objectName: "maskTrackParam_"+modelData.key; Layout.preferredWidth: 76; text: String(Number((panel.ctl.state.mask || {})[modelData.key] || 0)*100); onEditingFinished: panel.ctl.setMask(modelData.key,Number(text.replace(",","."))/100) }
                }
            }
            Label { text: "Correções no tempo original da fonte (segundos). X/Y deslocam a trajetória em % do quadro; os pontos são interpolados. A forma acompanha também rotação/escala medidas. Borda suave acompanha a forma."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
            RowLayout {
                TextField { id: fixTime; objectName: "maskTrackFixTime"; text: String(panel.ctl.state.begin || 0); Layout.preferredWidth: 74; Accessible.name: "Tempo da correção na fonte (s)" }
                TextField { id: fixX; objectName: "maskTrackFixX"; text: "0"; Layout.preferredWidth: 60; Accessible.name: "Correção X (%)" }
                TextField { id: fixY; objectName: "maskTrackFixY"; text: "0"; Layout.preferredWidth: 60; Accessible.name: "Correção Y (%)" }
                PvsButton { objectName: "maskTrackCorrect"; text: "Corrigir"; onClicked: panel.ctl.correct(Number(fixTime.text.replace(",",".")),Number(fixX.text.replace(",","."))/100,Number(fixY.text.replace(",","."))/100) }
            }
            Repeater {
                model: panel.ctl.state.corrections || []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Label { text: Number(modelData.t).toFixed(3)+" s · "+Number(modelData.dx*100).toFixed(2)+"%, "+Number(modelData.dy*100).toFixed(2)+"%"; Layout.fillWidth: true; color: Theme.muted }
                    PvsButton { text: "Remover ponto"; small: true; onClicked: panel.ctl.removeCorrection(modelData.t) }
                }
            }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            PvsButton { objectName: "maskTrackApply"; text: "Aplicar máscara"; enabled: panel.ctl.ready; onClicked: panel.ctl.apply() }
            PvsButton { objectName: "maskTrackRemove"; text: "Remover máscara"; enabled: !panel.ctl.busy; onClicked: panel.ctl.remove() }
        }
        Label { text: "Rastreamento por textura em CPU, até dez minutos e 30 amostras/s. Em dois sentidos, a região deve cobrir o alvo no playhead; o quadro de análise mais próximo é mostrado acima. Alvo uniforme, oclusão ou movimento ambíguo pode exigir outro trecho/região e correção manual. O resultado recorta o clipe e revela a faixa inferior; nenhuma edição é aplicada durante a análise."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
    }
}
