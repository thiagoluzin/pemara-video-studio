import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    property var controller: null
    readonly property var state: controller ? controller.state : ({active:false,message:"Programa indisponível."})
    readonly property var luminance: state.hdrLuminance || ({available:false,message:"Luminância HDR indisponível."})
    readonly property bool nitsView: selector.currentIndex>=4
    spacing: 5
    RowLayout {
        Layout.fillWidth: true
        Switch {
            objectName: "programScopesEnabled"
            text: "Scopes do Programa"
            enabled: !!panel.controller
            checked: !!(panel.controller && panel.controller.enabled)
            onToggled: if (panel.controller) panel.controller.setEnabled(checked)
        }
        Item {Layout.fillWidth:true}
        PvsButton {
            objectName: "programScopesRefresh"
            text: "Atualizar"
            small: true
            enabled: !!(panel.controller && panel.controller.enabled)
            onClicked: panel.controller.refreshNow()
        }
    }
    ComboBox {
        id: selector
        objectName: "programScopesKind"
        Layout.fillWidth: true
        model: ["Waveform Y′", "Parade R′G′B′", "Vectorscope Cb/Cr", "Histograma de código", "Waveform HDR em nits", "Parade HDR em nits"]
        enabled: !!(panel.controller && panel.controller.enabled)
    }
    Label {
        objectName: "programScopesStatus"
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: Theme.muted
        text: panel.state.active
              ? panel.state.matrix+" · "+panel.state.transfer+" · "+panel.state.bits+" bits · faixa "+panel.state.range
                +"\nPTS "+(panel.state.ptsUs/1000000).toFixed(3)+" s · "+panel.state.samples+" amostras (até 192×108; atualização automática até 4 Hz)"
              : panel.state.message
    }
    Label {
        Layout.fillWidth:true
        wrapMode:Text.Wrap
        color:Theme.muted
        visible:!!panel.state.active
        text: panel.nitsView
              ? (panel.luminance.available ? panel.luminance.model+" · primárias "+panel.luminance.primaries
                 +"\nEixo vertical logarítmico · mín. "+Number(panel.luminance.minimum).toFixed(2)+" / máx. "+Number(panel.luminance.maximum).toFixed(2)+" / P95 "+Number(panel.luminance.percentile95).toFixed(2)+" nits"
                 : panel.luminance.message)
              : selector.currentIndex < 2
              ? "Eixo vertical −10 a 110 "+panel.state.unit+" · mín. "+Number(panel.state.minimum).toFixed(1)+" / máx. "+Number(panel.state.maximum).toFixed(1)
              : selector.currentIndex === 2 ? "Cb: −0,6 → +0,6 · Cr: +0,6 → −0,6 · centro neutro"
              : "Horizontal: código 0 → máximo (Y′) / R′G′B′ 0 → 1 · vertical: frequência relativa"
    }
    Canvas {
        id: graph
        objectName:"programScopesGraph"
        Layout.fillWidth:true
        Layout.preferredHeight:180
        visible:!!panel.state.active && (!panel.nitsView || !!panel.luminance.available)
        onWidthChanged:requestPaint()
        onHeightChanged:requestPaint()
        Connections {target:panel;function onStateChanged(){graph.requestPaint()}}
        Connections {target:selector;function onCurrentIndexChanged(){graph.requestPaint()}}
        onPaint: {
            var c=getContext("2d");c.clearRect(0,0,width,height);
            c.fillStyle="#10171d";c.fillRect(0,0,width,height);
            if(!panel.state.active || (panel.nitsView && !panel.luminance.available))return;
            c.strokeStyle="#45525b";c.lineWidth=1;
            var ticks=panel.nitsView && panel.luminance.available ? panel.luminance.axisTicks : [0,1,2,3,4];
            for(var grid=0;grid<ticks.length;grid++){
                var lineY=panel.nitsView ? (1-Math.log(1+ticks[grid])/Math.log(1+panel.luminance.referencePeakNits))*height
                          : selector.currentIndex<2 ? (1.1-grid*.25)/1.2*height : grid*height/4;
                c.beginPath();c.moveTo(0,lineY);c.lineTo(width,lineY);c.stroke();
                if(panel.nitsView){c.fillStyle="#aabbc6";c.fillText(String(ticks[grid]),3,Math.max(10,Math.min(height-2,lineY-2)));}
            }
            if(!panel.state.active)return;
            if(panel.nitsView && !panel.luminance.available)return;
            var mode=selector.currentIndex;
            if(mode===3){
                var hist=panel.state.histogram;var colors=["#dddddd","#ff6666","#66ee88","#66aaff"];
                for(var channel=0;channel<4;channel++){
                    c.strokeStyle=colors[channel];c.beginPath();
                    for(var bin=0;bin<64;bin++){
                        var y=height*(1-hist[channel][bin]);var x=bin*width/63;
                        if(bin===0)c.moveTo(x,y);else c.lineTo(x,y);
                    }c.stroke();
                }return;
            }
            var arrays=mode===5 ? panel.luminance.parade : mode===4 ? [panel.luminance.waveform]
                      : mode===1 ? panel.state.parade : [mode===2 ? panel.state.vectorscope : panel.state.waveform];
            var paints=mode===1 || mode===5 ? ["#ff6666","#66ee88","#66aaff"] : ["#dcecf1"];
            var bands=arrays.length;
            for(var band=0;band<bands;band++){
                c.fillStyle=paints[band];
                for(var cell=0;cell<4096;cell++){
                    var alpha=arrays[band][cell];if(!alpha)continue;c.globalAlpha=alpha;
                    c.fillRect((band*64+cell%64)*width/(64*bands),Math.floor(cell/64)*height/64,width/(64*bands)+.5,height/64+.5);
                }
            }
            c.globalAlpha=1;
            if(mode===2){c.strokeStyle="#74828a";c.beginPath();c.moveTo(width/2,0);c.lineTo(width/2,height);c.moveTo(0,height/2);c.lineTo(width,height/2);c.stroke();}
        }
    }
    Label {
        Layout.fillWidth:true
        wrapMode:Text.Wrap
        color:Theme.muted
        visible:!!panel.state.active
        text:panel.nitsView && panel.luminance.available
             ? "Nits calculados do sinal decodificado, não medidos no monitor. RGB′ fora de 0–1: "+panel.luminance.outOfDomainSamples+" amostras limitadas para aplicar a curva. HLG usa o modelo indicado; não infere o pico real da tela."
             : "Amostras do quadro decodificado, antes da apresentação no monitor. Parade usa a matriz declarada no quadro; valores fora do gráfico são contados: abaixo do preto "+panel.state.belowBlack+", acima do branco "+panel.state.aboveWhite+". Não mede luminância física."
    }
}
