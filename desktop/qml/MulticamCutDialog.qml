import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: editor
    objectName: "multicamCutEditor"
    required property var controller
    property int cutIndex: -1
    property string angleId: ""
    title: "Ajustar corte da fila"
    modal: true
    width: Math.min(480,parent ? parent.width-32 : 480)
    function begin(index) {
        var cut=controller.cuts[index];if (!cut) return;
        cutIndex=index;angleId=cut.angleId;
        start.text=String(cut.start);duration.text=String(cut.duration);open();
    }
    contentItem: ColumnLayout {
        Label {text:"Câmera"}
        ComboBox {
            objectName:"multicamEditCamera"
            Layout.fillWidth:true
            model:editor.controller.angles;textRole:"name"
            currentIndex:model.findIndex(a => a.angleId===editor.angleId)
            onActivated:editor.angleId=model[currentIndex].angleId
        }
        Label {text:"Início sincronizado (s)"}
        TextField {id:start;objectName:"multicamEditStart";Layout.fillWidth:true;selectByMouse:true}
        Label {text:"Duração (s)"}
        TextField {id:duration;objectName:"multicamEditDuration";Layout.fillWidth:true;selectByMouse:true}
        Label {
            Layout.fillWidth:true;wrapMode:Text.Wrap
            text:editor.controller.lastError;color:Theme.red
        }
        RowLayout {
            PvsButton {text:"Cancelar";onClicked:editor.close()}
            PvsButton {
                objectName:"multicamEditSave";text:"Salvar corte";variant:"primary"
                onClicked:if (editor.controller.editCut(editor.cutIndex,editor.angleId,
                    Number(start.text.replace(",",".")),Number(duration.text.replace(",",".")))) editor.close()
            }
        }
    }
}
