import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia

// Program Monitor (plano Premiere, itens 7 / 152-156). Fala SOMENTE com o
// PlayerController via `controller`; o QML nao possui estado de edicao.
//
// O que ja existia (previa arquivo/timeline, transporte, seek, mudo) foi
// mantido. Zoom/guias são visuais; a resolução controla o cache composto.
//
//   152 Program Monitor .... zoom Ajustar/100%/200% + resolucao de exibicao
//   153 Comparison View .... linha divisoria arrastavel + selos A/B
//   154 Safe Margins ....... action safe 90% + title safe 80%
//   155 Guides .............. tercos + centro
//   156 Snap to Guides ..... (texto/gráficos encaixam; o motor de snap mora no
//                            core — aqui o monitor so mostra as guias)
//
// Espelha `.editor-preview-panel` do frontend web: palco escuro arredondado,
// estado vazio com o selo de play e o transporte embaixo.
PvsPanel {
    id: playerPane
    objectName: "programMonitor"
    required property var controller
    property var commandHost: null
    // Legenda ativa (item 121): lida do CaptionController no playhead. Pode
    // ser null quando o monitor nao tem acesso ao controller de legendas.
    property var captionController: null
    property var activeCaption: ({})
    readonly property var preview: controller.preview

    readonly property bool temMidia: playerPane.controller.hasMedia
    readonly property bool naTimeline: playerPane.controller.mode === "sequence"

    // ---- estado do monitor (view-only, nao e edicao) ------------------
    property string zoomMode: "Ajustar"
    readonly property string playbackResolution: preview && preview.divisor !== 1 ? "1/" + preview.divisor : "Total"
    property bool showSafeMargins: false
    property bool showGuides: false
    property bool showTransparency: false
    property bool comparisonMode: false
    // 0..1: onde a linha de comparacao corta o palco.
    property real comparePos: 0.5

    ProgramOutput {
        controller: playerPane.controller
        commandHost: playerPane.commandHost
        hostWindow: playerPane.Window.window
    }

    title: "Programa"
    subtitle: !playerPane.temMidia
              ? "Nenhuma mídia selecionada"
              : (playerPane.naTimeline && preview && preview.managed ? preview.message
                 : (playerPane.naTimeline ? "Timeline" : playerPane.nomeDoArquivo()))

    function nomeDoArquivo() {
        var s = String(playerPane.controller.source || "");
        if (s === "")
            return "Mídia carregada";
        var partes = s.replace(/\\/g, "/").split("/");
        return partes[partes.length - 1];
    }

    function fmt(ms) {
        var total = Math.floor((ms || 0) / 1000);
        var m = Math.floor(total / 60);
        var s = total % 60;
        return (m < 10 ? "0" + m : m) + ":" + (s < 10 ? "0" + s : s);
    }

    ProgramAudioMeter {
        Layout.fillWidth: true
        levels: playerPane.controller.audioLevels
    }

    // ---- barra do monitor -------------------------------------------
    ScrollView {
        id: monitorToolbarScroll
        objectName: "programToolbarScroll"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: Math.min(monitorToolbar.implicitHeight,
                                        Math.max(Theme.controlHeight + 4, playerPane.height * 0.22))
        contentWidth: availableWidth
        contentHeight: monitorToolbar.implicitHeight
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        Flow {
            id: monitorToolbar
            width: monitorToolbarScroll.availableWidth
            spacing: 8

        ComboBox {
            id: zoomBox
            objectName: "programZoomMode"
            width: 110
            height: Theme.controlHeight
            model: ["Ajustar", "100%", "200%"]
            currentIndex: ["Ajustar", "100%", "200%"].indexOf(playerPane.zoomMode)
            ToolTip.text: "100%: um pixel da imagem apresentada por pixel da tela; 200%: dois. Considera rotação, proporção de pixel e escala da tela. Usa o quadro da prévia atual, sem aumentar sua resolução."
            ToolTip.visible: zoomBox.hovered
            onActivated: playerPane.zoomMode = currentText
        }
        Label {
            text: "Play"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            Accessible.name: "Qualidade da prévia durante reprodução"
        }
        ComboBox {
            id: resolBox
            objectName: "previewResolution"
            width: 96
            height: Theme.controlHeight
            model: ["Total", "1/2", "1/4", "1/8"]
            currentIndex: preview ? [1, 2, 4, 8].indexOf(preview.playbackDivisor) : 0
            enabled: !!preview && playerPane.naTimeline
            ToolTip.text: "Resolução da prévia composta; não altera a exportação"
            ToolTip.visible: resolBox.hovered
            onActivated: { if (preview) preview.setPlaybackDivisor([1, 2, 4, 8][currentIndex]); }
        }
        Label {
            text: "Pausa"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            Accessible.name: "Qualidade da prévia pausada"
        }
        ComboBox {
            id: pausedResolBox
            objectName: "pausedPreviewResolution"
            width: 96
            height: Theme.controlHeight
            model: ["Total", "1/2", "1/4", "1/8"]
            currentIndex: preview ? [1, 2, 4, 8].indexOf(preview.pausedDivisor) : 0
            enabled: !!preview && playerPane.naTimeline
            ToolTip.text: "Qualidade para pausa e busca quadro a quadro; preserva o playhead"
            ToolTip.visible: pausedResolBox.hovered
            onActivated: { if (preview) preview.setPausedDivisor([1, 2, 4, 8][currentIndex]); }
        }
        CheckBox {
            objectName: "regionPreviewOnly"
            text: "Prévia In/Out"
            checked: preview ? preview.regionOnly : false
            enabled: !!preview && playerPane.naTimeline
            onToggled: { if (preview) preview.setRegionOnly(checked); }
            ToolTip.text: "Guarda e reproduz somente a região marcada com I/O. Fora dela, o Programa fica vazio; Play começa na região. Desmarque para compor toda a sequência. Não altera a exportação."
            ToolTip.visible: hovered
        }
        CheckBox {
            objectName: "highQualityPlayback"
            text: "Alta qualidade"
            checked: preview ? preview.highQualityPlayback : true
            enabled: !!preview && playerPane.naTimeline
            onToggled: { if (preview) preview.setHighQualityPlayback(checked); }
            ToolTip.text: "Preserva mais detalhes na compressão da prévia. Desmarque para um rascunho que pode compor mais rápido, com mais artefatos. Não altera o áudio, FPS nem a exportação. Os efeitos continuam compostos na resolução do projeto."
            ToolTip.visible: hovered
        }
        Label {
            objectName: "previewCompositionCost"
            id: previewCompositionCostLabel
            visible: playerPane.naTimeline && preview && preview.managed && preview.state === "ready"
            text: !preview ? "" : (preview.compositionCacheHit
                  ? "Cache reutilizado"
                  : (preview.compositionDurationMs >= 0
                     ? "Prévia " + (preview.compositionDurationMs / 1000).toFixed(2) + " s"
                     : "Prévia sem medição"))
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            ToolTip.text: "Tempo no worker de composição da prévia. "
                + "Não inclui espera de fila ou mede o decoder do TV Box."
            ToolTip.visible: previewCompositionCostHover.hovered
            HoverHandler { id: previewCompositionCostHover }
        }
        Label {
            objectName: "previewRealQuality"
            id: previewRealQualityLabel
            visible: playerPane.naTimeline && preview && preview.managed
                     && preview.state === "ready"
                     && playerPane.controller.composedQualityLabel !== ""
            text: "Qualidade: " + playerPane.controller.composedQualityLabel
            color: Theme.text
            font.pixelSize: Theme.fontSm
            Accessible.name: "Qualidade real da prévia composta"
            Accessible.description: text
            ToolTip.text: "Resolução e perfil efetivamente compostos no arquivo de prévia atual ("
                + playerPane.controller.composedQualityLabel + "). Não altera a exportação final."
            ToolTip.visible: previewRealQualityHover.hovered
            HoverHandler { id: previewRealQualityHover }
        }
        Label {
            objectName: "previewFrameRate"
            id: previewFrameRateLabel
            visible: playerPane.naTimeline && preview && preview.managed
                     && preview.state === "ready" && playerPane.controller.sequencePlaying
                     && (playerPane.controller.frameDropMetrics.measurementFrames || 0) > 1
            text: "FPS: " + (playerPane.controller.frameDropMetrics.measuredFps || 0).toFixed(1)
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            ToolTip.text: "Quadros válidos por segundo entregues ao VideoSink nesta reprodução. "
                + "Não mede confirmação de apresentação pela tela ou GPU."
            ToolTip.visible: previewFrameRateHover.hovered
            HoverHandler { id: previewFrameRateHover }
        }
        Label {
            objectName: "decoderAccelerationStatus"
            id: decoderAccelerationStatus
            visible: playerPane.naTimeline && preview && preview.managed
                     && preview.state === "ready"
            text: playerPane.controller.decoderAccelerationLabel
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            Accessible.name: "Estado do decoder da prévia"
            ToolTip.text: playerPane.controller.decoderAccelerationDetail
            ToolTip.visible: decoderAccelerationHover.hovered
            HoverHandler { id: decoderAccelerationHover }
        }
        Label {
            objectName: "transportSpeedIndicator"
            visible: playerPane.naTimeline && playerPane.controller.transportLabel !== ""
            text: playerPane.controller.transportLabel
            color: Theme.accent
            font.pixelSize: Theme.fontSm
            Accessible.name: "Velocidade de reprodução"
        }
        Label {
            objectName: "droppedFrameIndicator"
            readonly property string droppedFrameTooltip: "Omitidos: "
                + (playerPane.controller.frameDropMetrics.dropped || 0)
                + " de " + (playerPane.controller.frameDropMetrics.expected || 0)
                + " esperados (" + (playerPane.controller.frameDropMetrics.received || 0)
                + " apresentados) · Janela: "
                + (playerPane.controller.frameDropMetrics.measurementFrames || 0)
                + " quadros em "
                + Number(playerPane.controller.frameDropMetrics.measurementSeconds || 0).toFixed(2)
                + " s"
            visible: playerPane.naTimeline && preview && preview.managed
                     && preview.state === "ready"
            text: "Omitidos: " + (playerPane.controller.frameDropMetrics.dropped || 0)
            color: (playerPane.controller.frameDropMetrics.dropped || 0) > 0 ? Theme.yellow : Theme.muted
            font.pixelSize: Theme.fontSm
            Accessible.name: "Quadros omitidos na prévia"
            Accessible.description: droppedFrameTooltip
            ToolTip.text: droppedFrameTooltip
            ToolTip.visible: droppedFrameHover.hovered
            HoverHandler { id: droppedFrameHover }
        }
        Label {
            objectName: "frameDropPeriodIndicator"
            visible: playerPane.naTimeline && preview && preview.managed
                     && preview.state === "ready"
                     && (playerPane.controller.frameDropMetrics.expected || 0) > 0
            text: (playerPane.controller.frameDropMetrics.received || 0) + "/"
                  + (playerPane.controller.frameDropMetrics.expected || 0) + " ("
                  + Number(playerPane.controller.frameDropMetrics.measurementSeconds || 0).toFixed(2) + " s)"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            Accessible.name: "Período de medição de quadros"
            Accessible.description: "Quadros recebidos por esperados e duração da janela de medição atual"
        }
        PvsButton {
            objectName: "resetDroppedFrameIndicator"
            readonly property string unavailableReason: enabled ? "" : "Nenhuma medição de quadros ativa para zerar."
            small: true
            text: "Zerar"
            visible: playerPane.naTimeline && preview && preview.managed
                     && preview.state === "ready"
            enabled: (playerPane.controller.frameDropMetrics.expected || 0) > 0
            Accessible.name: "Zerar contagem de quadros omitidos"
            Accessible.description: unavailableReason
                || "Reinicia a medição de quadros omitidos desta composição."
            ToolTip.text: unavailableReason || ("Quadros CFR com timestamps ausentes no monitor. "
                + "Contagem desta composição; atualizar ou zerar inicia outra medição.")
            ToolTip.visible: hovered
            onClicked: playerPane.controller.resetFrameDropMetrics()
        }
        PvsButton {
            id: btMargens
            text: "Margens"
            small: true
            checkable: true
            checked: playerPane.showSafeMargins
            ToolTip.text: "Margens seguras: ação 90% e título 80%"
            ToolTip.visible: btMargens.hovered
            onClicked: playerPane.showSafeMargins = !playerPane.showSafeMargins
        }
        PvsButton {
            id: btGuias
            text: "Guias"
            small: true
            checkable: true
            checked: playerPane.showGuides
            ToolTip.text: "Terços + centro"
            ToolTip.visible: btGuias.hovered
            onClicked: playerPane.showGuides = !playerPane.showGuides
        }
        PvsButton {
            id: btGrade
            text: "Grade"
            small: true
            checkable: true
            checked: playerPane.showTransparency
            ToolTip.text: "Grade de transparência"
            ToolTip.visible: btGrade.hovered
            onClicked: playerPane.showTransparency = !playerPane.showTransparency
        }
        PvsButton {
            id: btComparar
            text: "Comparar"
            small: true
            checkable: true
            checked: playerPane.comparisonMode
            ToolTip.text: "Vista de comparação A/B (arraste a linha)"
            ToolTip.visible: btComparar.hovered
            onClicked: playerPane.comparisonMode = !playerPane.comparisonMode
        }
        PvsButton {
            objectName: "previewRefresh"
            visible: playerPane.naTimeline && preview && preview.managed && preview.state === "ready"
            small: true
            text: "Atualizar prévia"
            onClicked: preview.retry()
        }
        PvsButton {
            objectName: "programFullscreenButton"
            readonly property string unavailableReason: playerPane.controller.composedActive
                ? "" : "Aguarde uma prévia composta do Programa."
            small: true
            text: "Tela cheia"
            enabled: unavailableReason === ""
            Accessible.name: "Programa em tela cheia"
            Accessible.description: unavailableReason || "Programa em tela cheia; Escape retorna ao editor"
            ToolTip.text: unavailableReason || "Programa em tela cheia; Escape retorna ao editor"
            ToolTip.visible: hovered
            onClicked: playerPane.controller.programOutput.toggleScreenName(playerPane.Screen.name)
        }
        ComboBox {
            objectName: "programOutputScreen"
            width: 230
            height: Theme.controlHeight
            model: playerPane.controller.programOutput.screens
            textRole: "label"
            currentIndex: playerPane.controller.programOutput.selectedIndex
            onActivated: playerPane.controller.programOutput.selectScreen(currentIndex)
        }
        PvsButton {
            objectName: "programCleanFeedButton"
            readonly property string unavailableReason: playerPane.controller.composedActive
                ? "" : "Aguarde uma prévia composta do Programa."
            small: true
            text: "Saída limpa"
            enabled: unavailableReason === ""
            Accessible.name: "Saída limpa do Programa"
            Accessible.description: unavailableReason || "Imagem do Programa na tela escolhida, com o mesmo áudio do editor"
            ToolTip.text: unavailableReason || "Imagem do Programa na tela escolhida, com o mesmo áudio do editor"
            ToolTip.visible: hovered
            onClicked: playerPane.controller.programOutput.toggleSelected()
        }
        PvsButton {
            objectName: "closeProgramOutputButton"
            small: true
            text: "Fechar saída"
            visible: playerPane.controller.programOutput.active
            onClicked: playerPane.controller.programOutput.close()
        }
    }

    }

    RowLayout {
        Layout.fillWidth: true
        visible: playerPane.naTimeline && preview && preview.managed && preview.state !== "ready"
        ProgressBar {
            Layout.fillWidth: true
            visible: preview && (preview.state === "waiting" || preview.state === "rendering")
            from: 0
            to: 100
            value: preview ? preview.progress : 0
            indeterminate: preview && preview.state === "waiting"
        }
        Label {
            Layout.fillWidth: true
            visible: preview && (preview.state === "error" || preview.state === "canceled")
            text: preview ? preview.message : ""
            wrapMode: Text.WordWrap
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        PvsButton {
            objectName: "previewAction"
            small: true
            text: preview && (preview.state === "waiting" || preview.state === "rendering")
                  ? "Cancelar prévia" : "Atualizar prévia"
            onClicked: {
                if (preview.state === "waiting" || preview.state === "rendering") preview.cancel();
                else preview.retry();
            }
        }
    }

    Rectangle {
        id: palco
        Layout.fillWidth: true
        Layout.fillHeight: true
        radius: Theme.radiusSm
        clip: true
        gradient: Gradient {
            orientation: Gradient.Vertical
            GradientStop { position: 0.0; color: Theme.stageGlow }
            GradientStop { position: 1.0; color: Theme.stage }
        }

        // Grade de transparencia (xadrez) atras do video.
        Canvas {
            id: xadrez
            anchors.fill: parent
            visible: playerPane.showTransparency && playerPane.temMidia
            onPaint: {
                var ctx = getContext("2d");
                var s = 18;
                ctx.clearRect(0, 0, width, height);
                var alt = false;
                for (var y = 0; y < height; y += s) {
                    alt = !alt;
                    for (var x = 0; x < width; x += s) {
                        ctx.fillStyle = ((x / s + y / s) % 2 < 1) ? Theme.gridA : Theme.gridB;
                        void alt;
                        ctx.fillRect(x, y, s, s);
                    }
                }
            }
            onVisibleChanged: requestPaint()
            Component.onCompleted: requestPaint()
        }

        PixelViewport {
            id: pixelViewport
            anchors.fill: parent
            anchors.margins: 2
            zoomMode: playerPane.zoomMode
            keepLastFrame: playerPane.controller.composedActive
            videoVisible: !playerPane.naTimeline || !preview || !preview.managed || playerPane.controller.composedActive
            Component.onCompleted: playerPane.controller.attachVideoSink(videoSink)
        }
        Label {
            objectName: "outsidePreviewRegion"
            anchors.centerIn: parent
            visible: playerPane.naTimeline && preview && preview.regionOnly
                     && preview.state === "ready" && !playerPane.controller.composedActive
            text: "Fora da prévia In/Out · Play inicia na região"
            color: Theme.muted
        }

        // ---- overlays (nao rolam com o zoom: sao do viewport) ---------
        // Margens seguras: acao 90% (5% de recuo), titulo 80% (10%).
        Rectangle {
            anchors.fill: parent
            anchors.margins: Math.min(parent.width, parent.height) * 0.05
            visible: playerPane.showSafeMargins && playerPane.temMidia
            color: "transparent"
            border.width: 1
            border.color: Theme.safeAction
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: Math.min(parent.width, parent.height) * 0.10
            visible: playerPane.showSafeMargins && playerPane.temMidia
            color: "transparent"
            border.width: 1
            border.color: Theme.safeTitle
        }

        // Guias: tercos + centro.
        Item {
            anchors.fill: parent
            visible: playerPane.showGuides && playerPane.temMidia
            Rectangle { x: parent.width / 3; width: 1; height: parent.height; color: Theme.guideThirds; opacity: 0.8 }
            Rectangle { x: parent.width * 2 / 3; width: 1; height: parent.height; color: Theme.guideThirds; opacity: 0.8 }
            Rectangle { y: parent.height / 3; height: 1; width: parent.width; color: Theme.guideThirds; opacity: 0.8 }
            Rectangle { y: parent.height * 2 / 3; height: 1; width: parent.width; color: Theme.guideThirds; opacity: 0.8 }
            Rectangle { x: parent.width / 2; width: 1; height: parent.height; color: Theme.guideCenter; opacity: 0.7 }
            Rectangle { y: parent.height / 2; height: 1; width: parent.width; color: Theme.guideCenter; opacity: 0.7 }
        }

        // Comparacao A/B: linha arrastavel + selos.
        Item {
            anchors.fill: parent
            visible: playerPane.comparisonMode && playerPane.temMidia
            Rectangle {
                x: parent.width * playerPane.comparePos - 1
                width: 2
                height: parent.height
                color: Theme.compareLine
                opacity: 0.9
            }
            Label {
                x: 8; y: 6
                text: "A · referência"
                color: Theme.compareLine
                font.pixelSize: Theme.fontSm
            }
            Label {
                anchors.right: parent.right
                anchors.rightMargin: 8
                y: 6
                text: "B · atual"
                color: Theme.compareLine
                font.pixelSize: Theme.fontSm
            }
            MouseArea {
                anchors.fill: parent
                onPressed: (mouse) => playerPane.comparePos = Math.min(0.95, Math.max(0.05, mouse.x / palco.width))
                onPositionChanged: (mouse) => {
                    if (pressed)
                        playerPane.comparePos = Math.min(0.95, Math.max(0.05, mouse.x / palco.width));
                }
            }
        }

        // Legenda WYSIWYG (item 121): reflete fonte, cor, posicao, area
        // segura, fundo, contorno e animacao da legenda ativa no playhead.
        // Fica no viewport (nao rola com o zoom), como os overlays acima.
        Item {
            id: captionLayer
            anchors.fill: parent
            visible: playerPane.temMidia
                     && playerPane.controller.mode === "sequence"
                     && !playerPane.controller.composedActive
                     && !(preview && preview.managed)
                     && !!playerPane.activeCaption.text
            property var st: playerPane.activeCaption.style || ({})
            property real marginX: st.safeArea ? parent.width * 0.10 : parent.width * 0.03
            property real marginY: st.safeArea ? parent.height * 0.10 : parent.height * 0.04
            property real maxW: parent.width - 2 * marginX
            // "fade" esmaece na entrada; "slide"/"pop" mostram cheias na
            // previsao (o export e a fonte autoritativa da animacao).
            opacity: {
                var a = playerPane.activeCaption;
                if (!a.style || a.style.animation !== "fade")
                    return 1;
                var local = (playerPane.controller.position / 1000) - (a.start || 0);
                return Math.max(0, Math.min(1, local / 0.25));
            }
            Item {
                id: capWrap
                anchors.horizontalCenter: parent.horizontalCenter
                y: {
                    if (captionLayer.st.position === "top")
                        return parent.marginY;
                    if (captionLayer.st.position === "center")
                        return (parent.height - height) / 2;
                    return parent.height - parent.marginY - height;
                }
                implicitWidth: capText.paintedWidth + (captionLayer.st.background ? 20 : 0)
                implicitHeight: capText.paintedHeight + (captionLayer.st.background ? 12 : 0)
                Rectangle {
                    anchors.fill: parent
                    visible: !!captionLayer.st.background
                    color: captionLayer.st.backgroundColorQml || Theme.captionBg
                    radius: 4
                }
                Text {
                    id: capText
                    anchors.centerIn: parent
                    width: Math.min(captionLayer.maxW, 2000)
                    text: playerPane.activeCaption.text || ""
                    color: captionLayer.st.fontColorQml || Theme.captionText
                    font.family: captionLayer.st.font || "Arial"
                    font.pixelSize: Math.max(
                        8, (captionLayer.st.fontSize || 0.055) * captionLayer.height)
                    font.bold: true
                    wrapMode: Text.WordWrap
                    horizontalAlignment: captionLayer.st.alignment === "left" ? Text.AlignLeft
                                       : captionLayer.st.alignment === "right" ? Text.AlignRight
                                       : Text.AlignHCenter
                    style: captionLayer.st.strokeWidth > 0 ? Text.Outline : Text.Normal
                    styleColor: captionLayer.st.strokeColorQml || Theme.captionStroke
                }
            }
        }

        Label {
            objectName: "programPixelPosition"
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 6
            visible: pixelViewport.inspected.x !== undefined && playerPane.temMidia
            text: "Imagem: " + (pixelViewport.inspected.x || 0) + ", " + (pixelViewport.inspected.y || 0)
                  + " · " + pixelViewport.imageWidth + "×" + pixelViewport.imageHeight
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            ToolTip.text: "Coordenadas da imagem apresentada, após rotação/proporção de pixel. Não são amostras RGB nem coordenadas do arquivo codificado."
            ToolTip.visible: pixelPositionHover.hovered
            HoverHandler { id: pixelPositionHover }
        }

        // Timecode + resolucao sobre o palco.
        Label {
            anchors.left: parent.left
            anchors.leftMargin: 8
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 6
            visible: playerPane.temMidia
            text: playerPane.fmt(playerPane.controller.position) + " / "
                  + playerPane.fmt(playerPane.controller.duration)
                  + " · " + playerPane.zoomMode + " · " + playerPane.playbackResolution
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }

        ColumnLayout {
            anchors.centerIn: parent
            width: Math.min(parent.width - 40, 420)
            spacing: 8
            visible: !playerPane.temMidia

            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                Layout.preferredWidth: 58
                Layout.preferredHeight: 58
                radius: 18
                color: Qt.rgba(1, 1, 1, 0.02)
                border.width: 1
                border.color: Theme.line
                Label {
                    anchors.centerIn: parent
                    text: "▶"
                    color: Theme.accent
                    font.pixelSize: 24
                }
            }
            Label {
                Layout.fillWidth: true
                text: "Seu corte aparece aqui"
                color: Theme.text
                font.pixelSize: 18
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
            }
            Label {
                Layout.fillWidth: true
                text: "Aperte ▶ num item da Biblioteca para pré-visualizar"
                color: Theme.muted
                font.pixelSize: Theme.fontMd
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
            }
            Label {
                Layout.fillWidth: true
                text: "Ou arraste o arquivo para a timeline e aperte Espaço"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10

        PvsButton {
            text: playerPane.controller.playing ? "Pausar" : "Reproduzir"
            variant: "primary"
            enabled: playerPane.temMidia
            onClicked: playerPane.controller.toggle()
        }
        PvsButton {
            id: btStop
            text: "⏹"
            small: true
            enabled: playerPane.temMidia
            ToolTip.text: "Parar"
            ToolTip.visible: btStop.hovered
            onClicked: playerPane.controller.stop()
        }
        Label {
            text: playerPane.fmt(playerPane.controller.position)
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        PvsSlider {
            Layout.fillWidth: true
            enabled: playerPane.controller.duration > 0
            from: 0
            to: Math.max(1, playerPane.controller.duration)
            value: playerPane.controller.position
            onMoved: playerPane.controller.seek(Math.round(value))
        }
        Label {
            text: playerPane.fmt(playerPane.controller.duration)
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        PvsButton {
            id: btMute
            text: playerPane.controller.muted ? "🔇" : "🔊"
            small: true
            variant: "ghost"
            ToolTip.text: "Mudo"
            ToolTip.visible: btMute.hovered
            onClicked: playerPane.controller.setMuted(!playerPane.controller.muted)
        }
    }

    Connections {
        target: playerPane.Window.window
        function onActiveFocusItemChanged() {
            var focused = playerPane.Window.window.activeFocusItem;
            for (var item = focused; item; item = item.parent) {
                if (item !== monitorToolbar) continue;
                var point = focused.mapToItem(monitorToolbar, 0, 0);
                var flick = monitorToolbarScroll.contentItem;
                if (point.y < flick.contentY) flick.contentY = point.y;
                else if (point.y + focused.height > flick.contentY + flick.height)
                    flick.contentY = Math.min(Math.max(0, flick.contentHeight - flick.height),
                                              point.y + focused.height - flick.height);
                break;
            }
        }
    }

    // Legenda (item 121): a previsao acompanha o playhead e o estilo.
    function updateCaption() {
        if (playerPane.captionController && playerPane.controller)
            playerPane.activeCaption = playerPane.captionController.captionForTime(
                playerPane.controller.position / 1000);
        else
            playerPane.activeCaption = ({});
    }

    Connections {
        target: playerPane.controller
        function onPositionChanged() { playerPane.updateCaption(); }
        function onPreviewChanged() {
            if (playerPane.naTimeline && !playerPane.controller.composedActive)
                pixelViewport.clearOutput();
        }
    }
    Connections {
        target: playerPane.captionController
        function onCaptionStyleChanged() { playerPane.updateCaption(); }
    }
    Component.onCompleted: playerPane.updateCaption()
}
