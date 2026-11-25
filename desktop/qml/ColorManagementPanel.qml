import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    property var controller: null
    readonly property var config: controller ? controller.colorPipeline : ({
        mode:"off",
        enabled:false,
        outputMode:"sdr709",
        outputTransfer:"bt709",
        gamutCompression:"perceptual",
        unknownPolicy:"reject",
        toneMap:"hable",
        legacy:false,
        sourcePeakNits:1000,
        targetNits:100,
        toneMapParam:1,
        inputOverrides:({})
    })
    readonly property var sources: controller ? controller.colorSources : []
    spacing: 5
    Label {text:"Interpretação e saída de cor";color:Theme.muted;font.pixelSize:Theme.fontXs}
    ComboBox {
        id: mode
        objectName:"colorPipelineMode"
        Layout.fillWidth:true
        property var modes:["off","metadata","pq","hlg","sdr709","sdr2020","sdr709full","p3"]
        model:["Sem gerenciamento por mídia","Ler metadados de cada mídia","Interpretar como HDR PQ / Rec.2020 limitado","Interpretar como HDR HLG / Rec.2020 limitado","Interpretar como SDR Rec.709 limitado","Interpretar como SDR Rec.2020 limitado","Interpretar como SDR Rec.709 completo","Interpretar como Display P3 (IEC 61966-2-1)"]
        currentIndex:modes.indexOf(panel.config.mode)
        displayText:panel.config.mode==="custom"?"Interpretação personalizada do projeto":currentText
        enabled:!!panel.controller
        onActivated:(i)=>panel.controller.setColorPipelineMode(modes[i])
    }
    ComboBox {
        id: outputTarget
        objectName:"colorOutputTarget"
        Layout.fillWidth:true
        enabled:!!panel.config.enabled
        property var modes:["sdr709","hdr10_pq","hdr_hlg","sdr2020","display_p3","work2020_sdr709"]
        model:[
            "Saída: SDR Rec.709 / BT.1886 (8 bits)",
            "Saída: HDR10 PQ / Rec.2020 (10 bits HEVC + SEI)",
            "Saída: HDR HLG / Rec.2020 (10 bits HEVC)",
            "Saída: Wide Gamut SDR Rec.2020 (10 bits HEVC)",
            "Saída: Display P3 / IEC 61966-2-1 (10 bits HEVC)",
            "Trabalho Rec.2020 (10 bits) → Saída SDR Rec.709"
        ]
        currentIndex:modes.indexOf(panel.config.outputMode || "sdr709")
        displayText:panel.config.outputMode==="custom"?"Saída personalizada do projeto":currentText
        onActivated:(i)=>panel.controller.setColorOutputMode(modes[i])
    }
    ComboBox {
        objectName:"colorGamutCompression"
        Layout.fillWidth:true
        enabled:!!panel.config.enabled
        property var modes:["perceptual","clip"]
        model:["Compressão de gamut: Perceptual (preserva neutros)","Compressão de gamut: Clip direto"]
        currentIndex:Math.max(0,modes.indexOf(panel.config.gamutCompression || "perceptual"))
        onActivated:(i)=>panel.controller.setColorPipelineOption("gamutCompression",modes[i])
    }
    Label {
        Layout.fillWidth:true
        wrapMode:Text.Wrap
        color:Theme.muted
        text: panel.config.legacy ? "Este projeto usa conversão antiga. Selecione um modo acima para configurar a interpretação por mídia."
              : panel.config.outputMode==="hdr10_pq" ? "Trabalho e saída HDR10 PQ Rec.2020 (10 bits HEVC, metadados Mastering Display e MaxCLL). Sem calibração física de monitor."
              : panel.config.outputMode==="hdr_hlg" ? "Trabalho e saída HDR HLG Rec.2020 (10 bits HEVC, transferência ARIB STD-B67)."
              : panel.config.outputMode==="sdr2020" ? "Trabalho e saída Wide Gamut SDR Rec.2020 (10 bits HEVC)."
              : panel.config.outputMode==="display_p3" ? "Trabalho e saída Wide Gamut Display P3 / SMPTE-432 (10 bits HEVC)."
              : panel.config.outputMode==="work2020_sdr709" ? "Compositor 10 bits em Rec.2020 seguido de compressão/tone mapping para saída SDR Rec.709."
              : "Entrada por mídia → trabalho e saída SDR Rec.709 (referência de exibição BT.1886). HDR é convertido antes dos efeitos."
    }
    ComboBox {
        objectName:"colorUnknownPolicy"
        Layout.fillWidth:true
        enabled:!!panel.config.enabled
        model:["Sem metadados: recusar e pedir interpretação","Sem metadados: assumir SDR Rec.709 e registrar a decisão"]
        currentIndex:panel.config.unknownPolicy==="sdr709"?1:0
        onActivated:(i)=>panel.controller.setColorPipelineOption("unknownPolicy",i===1?"sdr709":"reject")
    }
    ComboBox {
        objectName:"colorToneAlgorithm"
        Layout.fillWidth:true
        enabled:!!panel.config.enabled
        property var modes:["hable","reinhard","mobius","clip","linear","gamma","none"]
        model:["Tone mapping: Hable","Tone mapping: Reinhard","Tone mapping: Mobius","Tone mapping: Clip","Tone mapping: Linear","Tone mapping: Gamma","Sem tone mapping (HDR será recusado)"]
        currentIndex:Math.max(0,modes.indexOf(panel.config.toneMap))
        onActivated:(i)=>panel.controller.setColorPipelineOption("toneMap",modes[i])
    }
    Repeater {
        model:[{key:"sourcePeakNits",label:"Pico HDR usado no cálculo (nits)"},{key:"targetNits",label:"Branco SDR de referência (nits)"},{key:"toneMapParam",label:"Parâmetro do algoritmo"}]
        ColumnLayout {
            Layout.fillWidth:true
            visible:modelData.key!=="toneMapParam" || ["hable","none"].indexOf(panel.config.toneMap)<0
            Label {text:modelData.label;color:Theme.muted;font.pixelSize:Theme.fontXs}
            TextField {
                objectName:"colorPipeline_"+modelData.key
                Layout.fillWidth:true
                enabled:!!panel.config.enabled
                text:panel.config[modelData.key]!==undefined?String(panel.config[modelData.key]):""
                onEditingFinished:panel.controller.setColorPipelineOption(modelData.key,text)
            }
        }
    }
    Label {
        Layout.fillWidth:true
        wrapMode:Text.Wrap
        color:Theme.muted
        text:"Os nits acima são referências de cálculo, não uma medição ou ajuste do monitor. O antes/depois desliga só a correção criativa; a conversão técnica continua ativa."
    }
    Repeater {
        model:panel.sources
        ColumnLayout {
            Layout.fillWidth:true
            Label {text:modelData.label;Layout.fillWidth:true;elide:Text.ElideMiddle;color:Theme.text}
            Label {text:modelData.tags;Layout.fillWidth:true;wrapMode:Text.Wrap;color:Theme.muted;font.pixelSize:Theme.fontXs}
            ComboBox {
                objectName:"colorSource_"+modelData.assetId
                Layout.fillWidth:true
                enabled:!!panel.config.enabled
                property var modes:["inherit","metadata","pq","hlg","sdr709","sdr2020","sdr709full","p3"]
                model:["Herdar interpretação do projeto","Ler metadados desta mídia","HDR PQ / Rec.2020 limitado","HDR HLG / Rec.2020 limitado","SDR Rec.709 limitado","SDR Rec.2020 limitado","SDR Rec.709 completo","Display P3 / IEC 61966-2-1 limitado"]
                currentIndex:modes.indexOf(modelData.override)
                displayText:modelData.override==="custom"?"Interpretação personalizada desta mídia":currentText
                onActivated:(i)=>panel.controller.setSourceColorProfile(modelData.assetId,modes[i])
            }
        }
    }
    Label {
        visible:panel.sources.length>0
        Layout.fillWidth:true
        wrapMode:Text.Wrap
        color:Theme.muted
        font.pixelSize:Theme.fontXs
        text:"Informações catalogadas: primárias / transferência / matriz / faixa / formato. ‘?’ indica dado ausente. O pipeline v3 suporta saída HDR10/HLG/Wide Gamut 10 bits, alfa gerenciado e composições aninhadas gerenciadas; Dolby Vision continua recusado explicitamente."
    }
}
