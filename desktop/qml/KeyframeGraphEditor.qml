import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Editor de Curvas / Graph Editor (item 17 do plano).
//
// O plano pede "editor de curvas" com Value Graph e Speed Graph e as sete
// interpolacoes (Linear, Hold, Bezier, Auto Bezier, Continuous Bezier,
// Ease In, Ease Out). O Value Graph esta completo aqui.
//
// Duas decisoes que valem dizer:
//
// 1. **A MATEMATICA NAO ESTA NO QML.** A curva vem de `timeline.keyframeGraph`,
//    amostrada pelo MESMO `value_at` que monta os filtros do FFmpeg, e o
//    clique vira tempo/valor em `timeline.keyframeFromGraph`. Se o QML tivesse
//    uma segunda conta, o usuario desenharia uma curva no painel e o video
//    sairia com outra -- e um teste do nucleo tranca isso.
// 2. **O Speed Graph diz que nao existe.** Ele depende de keyframes de TEMPO
//    (item 18, Time remapping). Um botao que nao faz nada seria pior que a
//    nota no rodape.
//
// Os diamantes sao desenhados por Repeater (e nao por Canvas) de proposito: o
// teste de QML le a posicao de cada amostra na arvore VISUAL, entao o grafico
// fica provado pelo DADO, nao por pixel.
PvsPanel {
    id: painel
    objectName: "keyframeGraphEditor"

    flat: true

    property var timeline: null

    readonly property var dados: painel.timeline ? painel.timeline.keyframeGraph : ({})
    readonly property var curva: painel.dados.curva ? painel.dados.curva : []
    readonly property var pontos: painel.dados.pontos ? painel.dados.pontos : []
    readonly property var propriedades: painel.timeline ? painel.timeline.keyframeProps : []
    readonly property var tipos: painel.dados.tipos ? painel.dados.tipos : []
    readonly property bool animavel: painel.dados.animavel === true
    readonly property bool temClipe: painel.dados.temClipe === true
    readonly property real faixaMin: painel.dados.faixa ? painel.dados.faixa[0] : 0.0
    readonly property real faixaMax: painel.dados.faixa ? painel.dados.faixa[1] : 1.0

    function nomeTipo(chave) {
        var nomes = {
            "linear": "Linear",
            "hold": "Hold",
            "bezier": "Bezier",
            "ease-in": "Ease In",
            "ease-out": "Ease Out",
            "auto-bezier": "Auto Bezier",
            "continuous-bezier": "Contínuo"
        };
        return nomes[chave] ? nomes[chave] : chave;
    }
    function indiceDoTipo(chave) {
        return Math.max(0, painel.tipos.indexOf(chave));
    }
    function rotuloValor(valor) {
        return Math.abs(valor) >= 100 ? valor.toFixed(0) : valor.toFixed(2);
    }
    // Clique na area do grafico -> keyframe. A conta (tempo/valor) e do nucleo;
    // aqui so se repassa a posicao em pixels. O MouseArea chama ESTA funcao,
    // entao o teste de QML exercita o mesmo caminho do usuario.
    function clicarEm(px, py) {
        if (!painel.animavel || !painel.timeline)
            return;
        var kf = painel.timeline.keyframeFromGraph(px, py, area.width, area.height);
        painel.timeline.addKeyframe(kf.t, kf.v);
    }
    // Arrastar um diamante: mesma ideia, com o tempo de ORIGEM do gesto (a
    // ponte lembra onde o ponto esta enquanto o gesto dura).
    function arrastarPonto(tOriginal, px, py) {
        if (!painel.animavel || !painel.timeline)
            return;
        var kf = painel.timeline.keyframeFromGraph(px, py, area.width, area.height);
        painel.timeline.moveKeyframe(tOriginal, kf.t, kf.v);
    }

    // -- propriedades do clipe -------------------------------------------
    // O losango na marcacao marca as propriedades que JA tem keyframe.
    Flow {
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: painel.propriedades
            PvsButton {
                objectName: "curvaProp_" + modelData.prop
                small: true
                checkable: true
                text: modelData.rotulo + (modelData.quantos > 0 ? " ◆" : "")
                checked: painel.dados.prop === modelData.prop
                onClicked: painel.timeline.keyframeProp = modelData.prop
            }
        }
    }

    Label {
        objectName: "curvaLegenda"
        Layout.fillWidth: true
        text: painel.temClipe
            ? (painel.dados.rotulo + " em "
               + Number(painel.dados.tempoNoClipe).toFixed(2) + "s: "
               + painel.rotuloValor(painel.dados.valorNoTempo) + "   ·   "
               + painel.pontos.length + " keyframe(s) de "
               + Number(painel.dados.duracao).toFixed(2) + "s")
            : "Selecione vídeo, sobreposição ou um clipe com áudio para animar."
        color: painel.animavel ? Theme.muted : Theme.yellow
        font.pixelSize: Theme.fontXs
        elide: Text.ElideRight
    }

    // -- o grafico -------------------------------------------------------
    Rectangle {
        id: area
        objectName: "curvaArea"
        Layout.fillWidth: true
        Layout.preferredHeight: 150
        color: Theme.laneBg
        border.width: 1
        border.color: Theme.lineSoft
        radius: 8
        clip: true
        opacity: painel.animavel ? 1.0 : 0.45

        // O MouseArea vem ANTES dos desenhos: em QML o irmao declarado depois
        // fica por cima, e os retangulos da curva nao consomem evento nenhum --
        // o clique atravessa para ca. Os diamantes, sim, tem MouseArea proprio
        // (sao eles que se arrastam).
        MouseArea {
            id: areaMouse
            objectName: "curvaMouse"
            anchors.fill: parent
            enabled: painel.animavel
            z: 10
            preventStealing: true
            property real originTime: -1
            property bool movedPoint: false
            cursorShape: Qt.CrossCursor
            onPressed: function(mouse) {
                originTime = -1;
                movedPoint = false;
                for (var i = 0; i < painel.pontos.length; ++i) {
                    var point = painel.pontos[i];
                    var x = point.x * (area.width - 10) + 5;
                    var y = (1 - point.y) * (area.height - 10) + 5;
                    if (Math.abs(mouse.x - x) <= 10 && Math.abs(mouse.y - y) <= 10) {
                        originTime = point.t;
                        painel.timeline.beginKeyframeGesture(originTime);
                        break;
                    }
                }
            }
            onPositionChanged: function(mouse) {
                if (!pressed || originTime < 0)
                    return;
                movedPoint = true;
                painel.arrastarPonto(originTime, mouse.x, mouse.y);
            }
            onReleased: painel.timeline.endKeyframeGesture()
            onCanceled: painel.timeline.endKeyframeGesture()
            // Clicar cria/ajusta o keyframe no tempo e valor clicados.
            onClicked: function (mouse) {
                if (originTime < 0 && !movedPoint)
                    painel.clicarEm(mouse.x, mouse.y);
            }
        }

        Repeater {
            model: 3
            Rectangle {
                required property int index
                width: area.width
                height: 1
                y: area.height * (index + 1) / 4
                color: Theme.laneLine
            }
        }

        // A curva: uma amostra por ponto da polilinha que veio do nucleo.
        Repeater {
            model: painel.curva
            Rectangle {
                required property var modelData
                required property int index
                objectName: "curvaAmostra_" + index
                width: 3
                height: 3
                radius: 1.5
                color: Theme.accent2
                x: modelData.x * (area.width - width)
                y: (1.0 - modelData.y) * (area.height - height)
            }
        }

        // Os diamantes: keyframes de verdade.
        Repeater {
            model: painel.pontos
            Rectangle {
                required property var modelData
                required property int index
                objectName: "curvaPonto_" + index
                width: 10
                height: 10
                radius: 2
                rotation: 45
                color: Theme.accent
                border.width: 1
                border.color: Theme.accentInk
                x: modelData.x * (area.width - width)
                y: (1.0 - modelData.y) * (area.height - height)

                // The persistent areaMouse owns the gesture: replacing the
                // point delegates after refresh must not release the pointer.
            }
        }
    }

    // -- o losango e a lista de keyframes --------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        PvsButton {
            objectName: "curvaLosango"
            small: true
            enabled: painel.animavel
            text: painel.temClipe
                ? "◆ Keyframe no playhead" : "◆ Criar primeiro keyframe"
            onClicked: painel.timeline.toggleKeyframe(painel.timeline.keyframeTime())
        }
        PvsButton {
            objectName: "curvaRemoveNoPlayhead"
            small: true
            variant: "secondary"
            enabled: painel.animavel
            text: "Remover no playhead"
            onClicked: painel.timeline.removeKeyframe(painel.timeline.keyframeTime())
        }
    }

    // -- automacao (itens 344/345) ---------------------------------------
    // Modo Off/Read/Write/Latch/Touch + captura: enquanto "Gravando", o valor
    // do slider e amostrado no playhead a cada 100 ms (Write/Latch) e a cada
    // movimento (Touch). O modo decide o que fazer com os keyframes antigos.
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        Label {
            text: "Automação"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        ComboBox {
            id: comboAuto
            objectName: "curvaAutomacaoModo"
            Layout.preferredWidth: 108
            font.pixelSize: Theme.fontXs
            model: painel.timeline ? painel.timeline.automationModes : []
            currentIndex: {
                var modos = painel.timeline ? painel.timeline.automationModes : [];
                var atual = painel.timeline ? painel.timeline.automationMode : "off";
                var i = modos.indexOf(atual);
                return i < 0 ? 0 : i;
            }
            onActivated: if (painel.timeline) painel.timeline.setAutomationMode(currentText)
        }
        PvsButton {
            objectName: "curvaAutomacaoGrava"
            small: true
            variant: painel.timeline && painel.timeline.automationRecording ? "danger" : "primary"
            enabled: painel.animavel
            text: painel.timeline && painel.timeline.automationRecording
                  ? "Parar (" + painel.timeline.automationCount + ")"
                  : "Gravar"
            onClicked: {
                if (!painel.timeline)
                    return;
                if (painel.timeline.automationRecording)
                    painel.timeline.stopAutomation();
                else
                    painel.timeline.startAutomation();
            }
        }
        PvsButton {
            objectName: "curvaAutomacaoPonto"
            small: true
            variant: "secondary"
            enabled: painel.animavel
            text: "◆ no playhead"
            ToolTip.text: "Grava o valor atual no playhead conforme o modo"
            ToolTip.visible: hovered
            onClicked: if (painel.timeline) painel.timeline.recordAutomationAtPlayhead()
        }
    }

    PvsSlider {
        id: sliderAuto
        objectName: "curvaAutomacaoValor"
        Layout.fillWidth: true
        from: painel.faixaMin
        to: painel.faixaMax
        stepSize: (painel.faixaMax - painel.faixaMin) / 200
        value: painel.dados.valorNoTempo
        onMoved: if (painel.timeline && painel.timeline.automationRecording)
                     painel.timeline.automationSample(value)
    }

    Timer {
        id: timerAuto
        interval: 100
        repeat: true
        running: painel.timeline !== null && painel.timeline.automationRecording
        onTriggered: painel.timeline.automationSample(sliderAuto.value)
    }

    ListView {
        id: lista
        objectName: "curvaLista"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 6
        model: painel.pontos
        ScrollBar.vertical: ScrollBar {}

        delegate: ColumnLayout {
            id: linha
            required property var modelData
            required property int index
            width: lista.width
            spacing: 4

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Label {
                    text: "t " + Number(modelData.t).toFixed(2) + "s"
                    color: Theme.text
                    font.pixelSize: Theme.fontXs
                    Layout.preferredWidth: 62
                }
                ComboBox {
                    objectName: "curvaTipo_" + linha.index
                    Layout.fillWidth: true
                    font.pixelSize: Theme.fontXs
                    model: painel.tipos
                    currentIndex: painel.indiceDoTipo(modelData.tipo)
                    displayText: painel.nomeTipo(currentText)
                    onActivated: painel.timeline.setKeyframeType(
                        modelData.t, currentText)
                }
                PvsButton {
                    objectName: "curvaRemove_" + linha.index
                    small: true
                    variant: "danger"
                    text: "×"
                    onClicked: painel.timeline.removeKeyframe(modelData.t)
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                PvsSlider {
                    objectName: "curvaValor_" + linha.index
                    Layout.fillWidth: true
                    from: painel.faixaMin
                    to: painel.faixaMax
                    stepSize: (painel.faixaMax - painel.faixaMin) / 200
                    value: modelData.v
                    onPressedChanged: {
                        if (pressed)
                            painel.timeline.beginKeyframeGesture(modelData.t);
                        else
                            painel.timeline.endKeyframeGesture();
                    }
                    onMoved: painel.timeline.moveKeyframe(
                        modelData.t, modelData.t, value)
                }
                Label {
                    text: painel.rotuloValor(modelData.v)
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                    Layout.preferredWidth: 44
                    horizontalAlignment: Text.AlignRight
                }
            }
        }
    }

    Label {
        objectName: "curvaNotaTempo"
        Layout.fillWidth: true
        text: "Speed Graph (rampas de velocidade) depende de keyframes de TEMPO: "
              + "item 18 — Time remapping. Auto Bezier e Contínuo usam a mesma "
              + "tangente automática enquanto não houver alças manuais."
        color: Theme.muted
        font.pixelSize: Theme.fontXs
        wrapMode: Text.WordWrap
    }
}
