import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia

// Monitor de trim (P328).
//
// O monitor NAO edita: ele MOSTRA onde a midia acaba e devolve o gesto para
// o mesmo comando que a timeline usa (`dragBegin`/`dragTo`/`dragCommit`).
// Assim trava de clipe, par A/V, Sync Lock, duracao minima, limite de fonte
// e o historico (uma entrada por gesto) valem para as DUAS superficies -- nao
// ha segunda regra de edicao para manter em dia.
//
// O que ele mostra:
//   - as DUAS bordas do trecho (entrada e saida) arrastaveis;
//   - a entrada adjacente (midia antes do In) e a saida adjacente (midia
//     depois do Out), com o tempo que sobrou de cada lado;
//   - os LIMITES DE MIDIA (a marca vermelha): onde o arquivo acaba;
//   - a previa do arquivo na borda que esta sendo mexida.
//
// Os limites vem do nucleo (`trim_limits`): o painel mostra, nao recalcula.
PvsPanel {
    id: trim
    objectName: "trimMonitor"
    required property var controller
    required property var media
    // O transporte: o trim dinamico (P329) segue o playhead e grava quando o
    // transporte para.
    required property var player

    // Dados do trecho em edicao (do nucleo).
    property var info: ({})
    // "start" | "end" | "" -- a borda que o gesto esta pegando.
    property string edge: ""
    // Previa do gesto: onde a borda esta AGORA (o clipe so muda no fim).
    property real previewIn: -1
    property real previewOut: -1
    // A borda passou do limite da midia: o nucleo vai recusar o corte.
    property bool foraDoLimite: false
    property string aviso: ""

    readonly property bool ativo: !!(info && info.active === true)
    readonly property real tIn: ativo ? Number(info.timelineStart) : 0
    readonly property real tOut: ativo ? Number(info.timelineEnd) : 0
    readonly property real tLimIn: ativo ? Number(info.limitInTime) : 0
    readonly property real tLimOut: ativo ? Number(info.limitOutTime) : 1
    readonly property real duracao: Math.max(0.001, tOut - tIn)
    // Folga nas pontas: sem ela nao ha onde DESENHAR o "passou do limite".
    readonly property real folga: Math.max(0.2, duracao * 0.15)
    readonly property real bandaInicio: tLimIn - folga
    readonly property real bandaFim: tLimOut + folga
    readonly property real bandaSpan: Math.max(0.001, bandaFim - bandaInicio)
    // Quanto a previa se afasta da borda para mostrar a midia adjacente.
    readonly property real passo: 0.2
    // A borda que a previa está mostrando: "start" (entrada) ou "end" (saída).
    property string edgePrevia: "start"

    title: "Monitor de trim"
    subtitle: !ativo ? "Selecione um trecho na timeline"
                      : (String(info.label || "Trecho") + " · " + fmt(tIn) + " → " + fmt(tOut))

    // Posicao relativa (0..1) de um instante na banda.
    function xDe(t) { return (t - bandaInicio) / bandaSpan; }
    // Instante de uma posicao da banda.
    function tempoDe(x) { return bandaInicio + x * bandaSpan; }

    // Escala da banda (px por segundo) para o ima do monitor.
    function publicarEscala() {
        if (band.width <= 0 || trim.bandaSpan <= 0) return;
        trim.controller.setTrimMonitorScale(band.width / trim.bandaSpan);
    }

    function fmt(s) {
        s = Math.max(0, Number(s || 0));
        var m = Math.floor(s / 60);
        var r = (s % 60).toFixed(1);
        var rs = r < 10 ? "0" + r : r;
        return (m < 10 ? "0" + m : m) + ":" + rs;
    }

    function urlDaFonte() {
        if (!trim.ativo) return "";
        var assetId = String(trim.info.assetId || "");
        if (assetId === "") return "";
        return String(trim.media.sourcePlayableUrl(assetId, Number(trim.info.audioStream || 0)) || "");
    }

    // Instante do ARQUIVO que aparece na saida (o painel mostra o arquivo,
    // nao a timeline: e um monitor de midia).
    function posicaoPrevia() {
        if (!trim.ativo) return;
        var lado = trim.edge !== "" ? trim.edge : trim.edgePrevia;
        var t;
        if (lado === "end")
            t = trim.previewOut >= 0 ? trim.previewOut : trim.tOut + trim.passo;
        else
            t = trim.previewIn >= 0 ? trim.previewIn : trim.tIn - trim.passo;
        // A previa mostra a entrada adjacente (a media antes do In) ou a
        // saida adjacente (a media depois do Out) -- nunca alem do limite.
        if (lado !== "end") t = Math.max(trim.tLimIn, t);
        else t = Math.min(trim.tLimOut, t);
        var src = Number(trim.controller.trimMonitorSourceAt(t));
        if (mp.duration > 0)
            mp.setPosition(Math.max(0, Math.min(mp.duration, Math.round(src * 1000))));
    }

    function recarregarPrevia() {
        var url = trim.urlDaFonte();
        if (url === "") {
            mp.stop();
            mp.source = "";
            return;
        }
        if (url !== mp.source.toString()) {
            mp.stop();
            mp.source = url;
            return;
        }
        trim.posicaoPrevia();
    }

    function atualizar() {
        trim.info = trim.controller.trimMonitorInfo();
        trim.previewIn = -1;
        trim.previewOut = -1;
        trim.foraDoLimite = false;
        trim.aviso = "";
        trim.recarregarPrevia();
    }

    Component.onCompleted: trim.atualizar()

    Connections {
        target: trim.controller
        function onTrimModeChanged() { trim.atualizar(); }
        function onTimelineChanged() { if (trim.ativo) trim.atualizar(); }
        function onSelectionChanged() { if (trim.ativo) trim.atualizar(); }
        // Trim dinamico (P329): a borda acompanha o playhead durante o
        // transporte. NADA e gravado a cada quadro: o corte fica pendente e
        // vira UMA entrada de historico quando o transporte para.
        function onPlayheadChanged() {
            if (!trim.controller.dynamicTrimEnabled) return;
            if (!trim.ativo) return;
            var t = Number(trim.controller.dynamicTrimTo(trim.controller.playhead));
            if (trim.controller.trimEdge === "start")
                trim.previewIn = t;
            else
                trim.previewOut = t;
        }
    }

    Connections {
        target: trim.player
        function onPlayingChanged() {
            // O transporte parou: grava o que a borda acumulou.
            if (!trim.player.playing)
                trim.controller.endDynamicTrim();
        }
    }

    // ---- Faixa de trim ------------------------------------------------
    Rectangle {
        id: band
        Layout.fillWidth: true
        Layout.preferredHeight: 118
        radius: Theme.radiusSm
        color: Theme.stage
        border.width: 1
        border.color: Theme.lineSoft
        clip: true

        // O ima do monitor e medido nos pixels DELE: sem isto a tolerancia
        // da timeline (em segundos) engoliria qualquer movimento na banda.
        onWidthChanged: trim.publicarEscala()
        Component.onCompleted: trim.publicarEscala()

        // Entrada adjacente: a midia que existe antes do In.
        Rectangle {
            x: trim.xDe(trim.bandaInicio) * band.width
            width: Math.max(0, (trim.xDe(trim.tIn) - trim.xDe(trim.bandaInicio)) * band.width)
            height: parent.height
            color: Theme.surface2
            opacity: 0.85
        }
        // Saida adjacente: a midia que existe depois do Out.
        Rectangle {
            x: trim.xDe(trim.tOut) * band.width
            width: Math.max(0, (trim.xDe(trim.bandaFim) - trim.xDe(trim.tOut)) * band.width)
            height: parent.height
            color: Theme.surface2
            opacity: 0.85
        }
        // O trecho atual.
        Rectangle {
            x: trim.xDe(trim.tIn) * band.width
            width: Math.max(2, (trim.xDe(trim.tOut) - trim.xDe(trim.tIn)) * band.width)
            height: 44
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.accentSoft
            border.width: 1
            border.color: Theme.accent
        }
        // Limite da midia (a marca que o painel promete mostrar).
        Rectangle {
            objectName: "trimMonitorLimitIn"
            x: trim.xDe(trim.tLimIn) * band.width
            width: 2
            height: parent.height
            color: Theme.red
        }
        Rectangle {
            objectName: "trimMonitorLimitOut"
            x: trim.xDe(trim.tLimOut) * band.width
            width: 2
            height: parent.height
            color: Theme.red
        }
        // Borda de entrada (arrastavel).
        Rectangle {
            objectName: "trimMonitorIn"
            x: trim.xDe(trim.previewIn >= 0 ? trim.previewIn : trim.tIn) * band.width - 4
            width: 8
            height: parent.height
            color: trim.foraDoLimite && trim.edge === "start" ? Theme.red : Theme.trimHandle
        }
        // Borda de saida (arrastavel).
        Rectangle {
            objectName: "trimMonitorOut"
            x: trim.xDe(trim.previewOut >= 0 ? trim.previewOut : trim.tOut) * band.width - 4
            width: 8
            height: parent.height
            color: trim.foraDoLimite && trim.edge === "end" ? Theme.red : Theme.trimHandle
        }
        Label {
            anchors.left: parent.left
            anchors.leftMargin: 6
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 4
            visible: trim.ativo
            text: "entrada adjacente " + fmt(trim.info.handleBefore || 0)
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            anchors.right: parent.right
            anchors.rightMargin: 6
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 4
            visible: trim.ativo
            text: "saída adjacente " + fmt(trim.info.handleAfter || 0)
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            anchors.centerIn: parent
            visible: trim.ativo
            text: fmt(trim.duracao)
            color: Theme.text
            font.pixelSize: Theme.fontSm
            font.bold: true
        }

        // Gesto: pega a borda mais proxima e arrasta. Um unico MouseArea
        // (preenchendo a banda) evita a correcao de posicao do arraste: o
        // pixel do mouse e sempre relativo a mesma origem.
        MouseArea {
            id: area
            anchors.fill: parent
            cursorShape: trim.ativo ? Qt.SizeHorCursor : Qt.ArrowCursor
            onPressed: (m) => {
                if (!trim.ativo) { trim.aviso = "Abra o monitor de trim em um trecho da timeline."; return; }
                var xIn = trim.xDe(trim.tIn) * band.width;
                var xOut = trim.xDe(trim.tOut) * band.width;
                var dIn = Math.abs(m.x - xIn);
                var dOut = Math.abs(m.x - xOut);
                if (Math.min(dIn, dOut) > 18) {
                    trim.aviso = "Arraste a borda de entrada ou a de saída.";
                    return;
                }
                trim.edge = dIn <= dOut ? "start" : "end";
                trim.aviso = "";
                trim.previewIn = trim.tIn;
                trim.previewOut = trim.tOut;
                trim.controller.dragBegin(String(trim.info.clipId));
            }
            onPositionChanged: (m) => {
                if (!pressed || trim.edge === "") return;
                var alvo = trim.tempoDe(m.x / band.width);
                var resolvido = Number(trim.controller.trimMonitorDragTo(alvo, trim.edge));
                if (trim.edge === "start") trim.previewIn = resolvido;
                else trim.previewOut = resolvido;
                trim.foraDoLimite = (trim.edge === "start" && resolvido < trim.tLimIn - 1e-6)
                                 || (trim.edge === "end" && resolvido > trim.tLimOut + 1e-6);
                trim.posicaoPrevia();
            }
            onReleased: {
                if (trim.edge === "") return;
                trim.edge = "";
                trim.controller.dragCommit();
                trim.atualizar();
            }
            onCanceled: {
                if (trim.edge === "") return;
                trim.edge = "";
                trim.controller.dragCancel();
                trim.atualizar();
            }
        }
    }

    // ---- Previa do arquivo na borda -----------------------------------
    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: 90
        radius: Theme.radiusSm
        color: Theme.stage
        border.width: 1
        border.color: Theme.lineSoft
        clip: true

        VideoOutput {
            id: voTrim
            objectName: "trimMonitorVideoOutput"
            anchors.fill: parent
            anchors.margins: 2
            fillMode: VideoOutput.PreserveAspectFit
        }
        Label {
            anchors.centerIn: parent
            visible: !trim.ativo
            text: "Nenhum trecho em trim"
            color: Theme.muted
            font.pixelSize: Theme.fontMd
        }
    }

    MediaPlayer {
        Component.onCompleted: playerController.observeDecoderPlayer(this)
        id: mp
        objectName: "trimMonitorMediaPlayer"
        audioOutput: AudioOutput {}
        videoOutput: voTrim
        onDurationChanged: trim.posicaoPrevia()
        onPlaybackStateChanged: if (playbackState === MediaPlayer.StoppedState) trim.posicaoPrevia()
    }

    // ---- Numeros e acoes ----------------------------------------------
    GridLayout {
        Layout.fillWidth: true
        columns: 2
        columnSpacing: 8
        rowSpacing: 2
        visible: trim.ativo

        Label {
            text: "Entrada"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        Label {
            text: fmt(trim.tIn) + "  (fonte " + fmt(trim.info.sourceAtIn) + ")"
            color: Theme.text
            font.pixelSize: Theme.fontSm
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        Label {
            text: "Saída"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        Label {
            text: fmt(trim.tOut) + "  (fonte " + fmt(trim.info.sourceAtOut) + ")"
            color: Theme.text
            font.pixelSize: Theme.fontSm
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        Label {
            text: "Limite"
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        Label {
            text: trim.info.limitKind === "asset"
                  ? fmt(trim.tLimIn) + " → " + fmt(trim.tLimOut) + " do arquivo"
                  : (trim.info.limitKind === "sequence" ? "limite da sequência" : "sem limite")
            color: Theme.red
            font.pixelSize: Theme.fontSm
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        visible: trim.ativo
        PvsButton {
            id: btAdjIn
            objectName: "trimMonitorAdjacentIn"
            small: true
            checkable: true
            text: "Entrada adjacente"
            checked: trim.edgePrevia === "start"
            onClicked: { trim.edgePrevia = "start"; trim.posicaoPrevia(); }
            ToolTip.text: "Mostra a mídia que existe antes do In"
            ToolTip.visible: btAdjIn.hovered
        }
        PvsButton {
            id: btAdjOut
            objectName: "trimMonitorAdjacentOut"
            small: true
            checkable: true
            text: "Saída adjacente"
            checked: trim.edgePrevia === "end"
            onClicked: { trim.edgePrevia = "end"; trim.posicaoPrevia(); }
            ToolTip.text: "Mostra a mídia que existe depois do Out"
            ToolTip.visible: btAdjOut.hovered
        }
        Item { Layout.fillWidth: true }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        visible: trim.ativo
        PvsButton {
            id: btDinamico
            objectName: "trimMonitorDynamic"
            small: true
            checkable: true
            text: "Trim dinâmico"
            checked: trim.controller.dynamicTrimEnabled
            onClicked: trim.controller.dynamicTrimEnabled = !trim.controller.dynamicTrimEnabled
            ToolTip.text: "A borda acompanha o playhead durante o transporte"
            ToolTip.visible: btDinamico.hovered
        }
        PvsButton {
            id: btBordaDin
            objectName: "trimMonitorEdge"
            small: true
            checkable: true
            text: trim.controller.trimEdge === "start" ? "Borda: entrada" : "Borda: saída"
            onClicked: trim.controller.trimEdge =
                trim.controller.trimEdge === "start" ? "end" : "start"
            ToolTip.text: "Qual borda o monitor está mexendo"
            ToolTip.visible: btBordaDin.hovered
        }
        PvsButton {
            id: btJkl
            objectName: "trimMonitorJkl"
            small: true
            checkable: true
            text: "JKL trim"
            checked: trim.controller.jklTrimEnabled
            onClicked: trim.controller.jklTrimEnabled = !trim.controller.jklTrimEnabled
            ToolTip.text: "J/K/L movem a borda em vez do transporte (K fecha o gesto)"
            ToolTip.visible: btJkl.hovered
        }
        Item { Layout.fillWidth: true }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        visible: trim.ativo
        PvsButton {
            id: btRipple
            objectName: "trimMonitorRipple"
            small: true
            checkable: true
            text: "Ripple trim"
            checked: trim.controller.rippleTrimEnabled
            onClicked: trim.controller.rippleTrimEnabled = !trim.controller.rippleTrimEnabled
            ToolTip.text: "Ao aparar, desloca o restante da faixa e as faixas com Sync Lock"
            ToolTip.visible: btRipple.hovered
        }
        PvsButton {
            id: btSair
            objectName: "trimMonitorExit"
            small: true
            variant: "ghost"
            text: "Sair do monitor"
            onClicked: trim.controller.exitTrimMonitor()
            ToolTip.text: "Volta ao Programa e devolve transporte e foco"
            ToolTip.visible: btSair.hovered
        }
        Item { Layout.fillWidth: true }
    }

    Label {
        Layout.fillWidth: true
        visible: trim.aviso !== ""
        text: trim.aviso
        color: Theme.yellow
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
    }
}
