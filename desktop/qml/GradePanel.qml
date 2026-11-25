import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

// Painel de cor global do projeto (Onda 7 do core, sem UI ate agora).
// Sliders em PORCENTAGEM; o GradeController converte para a escala do
// FFmpeg e manda so o campo alterado (revisao fresca a cada chamada).
// `enabled` liga/desliga sem apagar os valores: da o antes/depois.
ColumnLayout {
    id: grade
    required property var controller

    spacing: 6
    Layout.fillWidth: true

    VideoScopesPanel {
        Layout.fillWidth: true
        controller: typeof playerController !== "undefined" && playerController ? playerController.videoScopes : null
    }
    ColorManagementPanel {
        Layout.fillWidth:true
        controller:grade.controller
    }

    // Estes dois ficam nulos enquanto o projeto nao esta carregado, e os
    // bindings abaixo avaliam mesmo com o painel invisivel: sem o guarda, cada
    // abertura do app cospe uma duzia de TypeError no log de diagnostico.
    readonly property var values: grade.controller ? grade.controller.grade : ({})
    readonly property var opts: (grade.controller && grade.controller.options)
                                ? grade.controller.options
                                : ({ fields: [], presets: [] })
    readonly property var blocks: grade.controller ? grade.controller.colorBlocks : ({curves:{},wheels:{},hslSecondary:{},lut:{}})

    function uiLabel(key) {
        var fields = grade.opts.fields || [];
        for (var i = 0; i < fields.length; i++) {
            if (fields[i].key === key) return fields[i].label;
        }
        return key;
    }
    function uiRange(key, fallback) {
        var fields = grade.opts.fields || [];
        for (var i = 0; i < fields.length; i++) {
            if (fields[i].key === key) return fields[i][fallback];
        }
        return fallback === "min" ? 0 : 100;
    }
    function uiDefault(key) {
        var fields = grade.opts.fields || [];
        for (var i = 0; i < fields.length; i++) {
            if (fields[i].key === key) return fields[i].default;
        }
        return 0;
    }

    // -- cabecalho ------------------------------------------------
    RowLayout {
        Layout.fillWidth: true
        Label {
            text: "Camada criativa de cor"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Item { Layout.fillWidth: true }
        Switch {
            objectName: "gradeEnabled"
            text: grade.values.enabled ? "Ativo" : "Desligado"
            checked: !!grade.values.enabled
            onToggled: grade.controller.setEnabled(checked)
        }
    }

    Label {
        visible: !grade.values.enabled
        text: "Camada criativa desligada — os ajustes ficam guardados. A conversão técnica por mídia mantém sua configuração."
        color: Theme.muted
        font.pixelSize: Theme.fontXs
        wrapMode: Text.Wrap
        Layout.fillWidth: true
    }

    // -- presets --------------------------------------------------
    Label {
        text: "Conversão de cor da sequência"
        color: Theme.muted
        font.pixelSize: Theme.fontXs
    }
    ComboBox {
        objectName: "toneMapSelector"
        Layout.fillWidth: true
        property var modes: ["none", "hdr_to_sdr", "log_to_709", "wide_to_sdr"]
        model: ["Sem conversão antiga", "HDR PQ → SDR (configurar por mídia)", "Log: exige perfil ou LUT específico", "SDR Rec.2020 → SDR Rec.709"]
        enabled: !grade.values.hasColorManagement
        currentIndex: Math.max(0, modes.indexOf(grade.values.toneMap || "none"))
        onActivated: (i) => grade.controller.setToneMap(modes[i])
    }
    Label {
        visible: !!grade.values.hasColorManagement
        text: "A conversão está definida no gerenciamento de cor avançado deste projeto."
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: Theme.muted
        font.pixelSize: Theme.fontXs
    }
    Flow {
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: grade.opts.presets || []
            PvsButton {
                text: modelData.label
                small: true
                variant: "ghost"
                onClicked: grade.controller.applyPreset(modelData.id)
            }
        }
    }

    // -- sliders --------------------------------------------------
    Repeater {
        // `fields` vem do core: adicionar um controle novo nao exige
        // mexer neste arquivo.
        model: grade.opts.fields || []
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Label {
                    text: modelData.label
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                }
                Item { Layout.fillWidth: true }
                Label {
                    text: modelData.unit === "EV" ? Number(slider.value).toFixed(1)+" EV" : Math.round(slider.value)+"%"
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                }
            }
            PvsSlider {
                id: slider
                objectName: "gradeSlider_" + modelData.key
                onPressedChanged: if (grade.controller) { if (pressed) grade.controller.beginGesture(modelData.key); else grade.controller.endGesture(); }
                Layout.fillWidth: true
                enabled: !!grade.values.enabled
                from: modelData.min
                to: modelData.max
                stepSize: modelData.step || 1
                // Le do controller a cada notify (padrao desktop de revisao
                // fresca); nao guarda copia propria para nao divergir.
                value: grade.values[modelData.key] !== undefined
                       ? grade.values[modelData.key] : modelData.default
                onMoved: grade.controller.setField(modelData.key, value)
            }
        }
    }

    RowLayout {
        Layout.fillWidth:true
        PvsButton {objectName:"gradeCopyCorrection";text:"Copiar cor";small:true;onClicked:grade.controller.copyCorrection()}
        PvsButton {objectName:"gradePasteCorrection";text:"Colar cor";small:true;enabled:!!(grade.controller && grade.controller.hasCopiedCorrection);onClicked:grade.controller.pasteCorrection()}
        PvsButton {objectName:"gradeBeforeAfter";text:grade.values.enabled?"Ver antes":"Ver depois";small:true;onClicked:grade.controller.setEnabled(!grade.values.enabled)}
    }
    Label {text:"Curvas de cor";color:Theme.text;font.bold:true}
    Label {text:"Copiar, colar e restaurar mantêm a conversão de cor da sequência.";Layout.fillWidth:true;wrapMode:Text.Wrap;color:Theme.muted;font.pixelSize:Theme.fontXs}
    ComboBox {id:curveChannel;objectName:"gradeCurveChannel";Layout.fillWidth:true;model:grade.opts.curveChannels || ["master","red","green","blue"]}
    ColorCurveEditor {
        objectName:"gradeColorCurveEditor"
        Layout.fillWidth:true
        enabled:!!grade.values.enabled
        points:grade.blocks.curves[curveChannel.currentText] || [[0,0],[1,1]]
        onBegan:grade.controller.beginGesture("curves")
        onCommitted:function(points){grade.controller.setCurve(curveChannel.currentText,points)}
        onEnded:grade.controller.endGesture()
    }
    PvsButton {text:"Remover curvas";small:true;onClicked:grade.controller.clearColorBlock("curves")}
    Label {text:"Rodas de cor · RGB";color:Theme.text;font.bold:true}
    ComboBox {id:wheelBand;objectName:"gradeWheelBand";Layout.fillWidth:true;model:grade.opts.wheelBands || ["lift","gamma","gain"]}
    Repeater {
        model:["r","g","b"]
        RowLayout {
            required property string modelData
            Layout.fillWidth:true
            Label {text:modelData.toUpperCase();color:Theme.muted;Layout.preferredWidth:18}
            PvsSlider {objectName:"gradeWheel_"+modelData;Layout.fillWidth:true;enabled:!!grade.values.enabled;from:-1;to:1;stepSize:.01;value:grade.blocks.wheels[wheelBand.currentText] ? grade.blocks.wheels[wheelBand.currentText][modelData] : 0;onPressedChanged:if(pressed)grade.controller.beginGesture("wheels");else grade.controller.endGesture();onMoved:grade.controller.setWheel(wheelBand.currentText,modelData,value)}
        }
    }
    PvsButton {text:"Remover rodas";small:true;onClicked:grade.controller.clearColorBlock("wheels")}
    Label {text:"HSL por faixa de cor";color:Theme.text;font.bold:true}
    ComboBox {id:hslBand;objectName:"gradeHslBand";Layout.fillWidth:true;model:grade.opts.hslBands || ["red","yellow","green","cyan","blue","magenta"]}
    Repeater {
        model:[{key:"hue",label:"Matiz",min:-180,max:180},{key:"saturation",label:"Saturação",min:-1,max:1},{key:"lightness",label:"Luminosidade",min:-1,max:1}]
        ColumnLayout {
            required property var modelData
            Layout.fillWidth:true
            Label{text:modelData.label;color:Theme.muted}
            PvsSlider {objectName:"gradeHsl_"+modelData.key;Layout.fillWidth:true;enabled:!!grade.values.enabled;from:modelData.min;to:modelData.max;stepSize:modelData.key==="hue"?1:.01;value:grade.blocks.hslSecondary[hslBand.currentText] ? grade.blocks.hslSecondary[hslBand.currentText][modelData.key] : 0;onPressedChanged:if(pressed)grade.controller.beginGesture("hslSecondary");else grade.controller.endGesture();onMoved:grade.controller.setHsl(hslBand.currentText,modelData.key,value)}
        }
    }
    PvsButton {text:"Remover HSL";small:true;onClicked:grade.controller.clearColorBlock("hslSecondary")}
    Label {text:"LUT 3D (.cube)";color:Theme.text;font.bold:true}
    RowLayout {
        Layout.fillWidth:true
        TextField {id:lutPath;objectName:"gradeLutPath";Layout.fillWidth:true;placeholderText:"Caminho do arquivo .cube"}
        PvsButton {objectName:"gradeLoadLut";text:"Importar";small:true;onClicked:grade.controller.setLut(lutPath.text)}
        PvsButton {text:"…";small:true;onClicked:lutDialog.open()}
    }
    FileDialog {id:lutDialog;nameFilters:["LUT 3D (*.cube)"];onAccepted:{lutPath.text=selectedFile.toString();grade.controller.setLut(selectedFile.toString());}}
    Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:grade.blocks.lut.name || "Nenhuma LUT aplicada";color:Theme.muted}
    PvsSlider {objectName:"gradeLutIntensity";Layout.fillWidth:true;enabled:!!grade.blocks.lut.path;from:0;to:1;stepSize:.01;value:grade.blocks.lut.intensity!==undefined?grade.blocks.lut.intensity:1;onPressedChanged:if(pressed)grade.controller.beginGesture("lut");else grade.controller.endGesture();onMoved:grade.controller.setLutIntensity(value)}
    PvsButton {text:"Remover LUT";small:true;onClicked:grade.controller.clearColorBlock("lut")}
    Label {text:"Referência de cor média";color:Theme.text;font.bold:true}
    ComboBox {id:matchTarget;objectName:"gradeMatchTarget";Layout.fillWidth:true;model:grade.controller?grade.controller.videoClips:[];textRole:"label";valueRole:"clipId"}
    ComboBox {id:matchReference;objectName:"gradeMatchReference";Layout.fillWidth:true;model:grade.controller?grade.controller.videoClips:[];textRole:"label";valueRole:"clipId"}
    Label {text:"Destino acima; referência abaixo. Mede os arquivos no início dos recortes, sem aplicar os efeitos existentes à medição.";Layout.fillWidth:true;wrapMode:Text.Wrap;color:Theme.muted;font.pixelSize:Theme.fontXs}
    RowLayout {
        PvsButton {objectName:"gradeMatchApply";text:"Aproximar referência";small:true;enabled:!!(grade.controller && !grade.controller.referenceBusy && matchTarget.currentValue!==undefined && matchReference.currentValue!==undefined && matchTarget.currentValue!==matchReference.currentValue);onClicked:grade.controller.matchReference(matchTarget.currentValue,matchReference.currentValue,1)}
        PvsButton {objectName:"gradeMatchCancel";text:"Cancelar";small:true;visible:!!(grade.controller && grade.controller.referenceBusy);onClicked:grade.controller.cancelReference()}
    }
    Label {text:grade.controller?grade.controller.referenceMessage:"";Layout.fillWidth:true;wrapMode:Text.Wrap;color:Theme.muted}
    PvsButton {
        objectName:"gradeReset"
        text: "Restaurar cor"
        Layout.fillWidth: true
        enabled: !!grade.values.enabled
        onClicked: grade.controller.reset()
    }
}
