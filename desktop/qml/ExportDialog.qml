import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Exportar (Fase 5, secoes 79 e 96): opcoes do dialogo, progresso
// real do FFmpeg (secao 80), abrir/revelar o MP4. O QML nao monta
// filtergraph (secao 78): so escolhe e acompanha.
Dialog {
    id: dlg
    required property var controller
    title: "Exportar"
    modal: true
    standardButtons: Dialog.Close
    width: 480
    height: Math.min(720, parent ? parent.height - 24 : 720)
    padding: Theme.pad

    property var opts: ({ resolutions: [], fps: [], containers: [] })
    property int resIndex: 0
    property int contIndex: 0
    property int encIndex: 0
    property int fpsIndex: 2
    property int compressionIndex: 0
    property string projectDefaultsKey: ""

    // Item 364: Render In/Out. A regiao vem do core (a mesma marcada com
    // I/O na timeline) e so e espelhada aqui pelo controller. `var` e nao
    // `real`: a chave ausente e `undefined`, que e o que desliga a opcao
    // quando nao ha regiao marcada.
    property var regiao: controller.region || ({})
    readonly property var exportPlan: {
        var revision = controller.planRevision;
        var res = (dlg.opts.resolutions || [])[dlg.resIndex] || {id: "source"};
        var cont = (dlg.opts.containers || [])[dlg.contIndex] || {id: "mp4"};
        var fpsList = dlg.opts.fps || [30.0];
        if (sizeCheck.checked && (!isFinite(Number(sizeField.text.replace(",", "."))) || Number(sizeField.text.replace(",", ".")) <= 0))
            return ({ok: false, summary: "Informe um tamanho máximo maior que zero, em MB."});
        return controller.exportSummary(res.id, cont.id, dlg.encIndex === 1 ? "nvenc" : "cpu",
            fpsList[dlg.fpsIndex] || 30.0, outField.text,
            ((dlg.opts.compressions || [])[dlg.compressionIndex] || {id: "original"}).id,
            sizeCheck.checked ? Number(sizeField.text.replace(",", ".")) : 0);
    }
    property bool temRegiao: regiao["in"] !== undefined && regiao["out"] !== undefined

    function formatarTempo(seg) {
        var total = Math.max(0, Number(seg) || 0);
        var m = Math.floor(total / 60);
        var s = total - m * 60;
        return (m < 10 ? "0" : "") + m + ":" + (s < 10 ? "0" : "") + s.toFixed(3);
    }

    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.line
    }

    onOpened: {
        dlg.controller.refreshRegion();
        dlg.opts = dlg.controller.exportOptions();
        if (!dlg.opts.nvencAvailable) dlg.encIndex = 0;
        if (dlg.projectDefaultsKey !== dlg.opts.projectDefaultsKey) {
            var fpsList = dlg.opts.fps || [30.0];
            var fi = fpsList.indexOf(dlg.opts.projectFps || 30.0);
            dlg.fpsIndex = fi >= 0 ? fi : 0;
            var resList = dlg.opts.resolutions || [];
            var ri = resList.findIndex(function (r) { return r.id === "source"; });
            dlg.resIndex = ri >= 0 ? ri : 0;
            dlg.projectDefaultsKey = dlg.opts.projectDefaultsKey || "";
        }
    }

    Connections {
        target: dlg.controller
        function onExportFailed(message) { errLabel.text = message; }
        function onExportFinished(path) { errLabel.text = ""; }
        function onErrorOccurred(message) { errLabel.text = message; }
        function onEncoderStatusChanged() {
            var next = Object.assign({}, dlg.opts);
            next.nvencAvailable = dlg.controller.encoderStatus.available === true;
            dlg.opts = next;
            if (!next.nvencAvailable) dlg.encIndex = 0;
        }
    }

    ScrollView {
        id: exportContentScroll
        objectName: "exportContentScroll"
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth

    ColumnLayout {
        width: exportContentScroll.availableWidth
        spacing: 10

        CheckBox {
            objectName: "tvBoxPresetCheck"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: "TV box leve — 480p, H.264 e áudio estéreo"
            checked: dlg.controller.tvBoxMode
            enabled: dlg.controller.state !== "working"
            onToggled: dlg.controller.setTvBoxMode(checked)
        }
        Label {
            visible: dlg.controller.tvBoxMode
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            wrapMode: Text.Wrap
            font.pixelSize: Theme.fontXs
            color: Theme.muted
            text: "MP4 · 854×480 · até 30 FPS · vídeo até 1,2 Mb/s · AAC 128 kb/s. Usa o idioma escolhido no inspetor. Para fonte HDR, aplique HDR → SDR no painel de cor antes de exportar."
        }

        Label { text: "Compressão e tamanho"; color: Theme.muted; font.pixelSize: Theme.fontXs }
        ComboBox {
            id: compressionBox
            objectName: "exportCompression"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            enabled: dlg.controller.state !== "working" && !dlg.controller.tvBoxMode
            model: (dlg.opts.compressions || []).map(function(c) { return c.label; })
            currentIndex: dlg.compressionIndex
            onActivated: (i) => dlg.compressionIndex = i
        }
        CheckBox {
            id: sizeCheck
            objectName: "exportLimitSize"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: "Comprimir por tamanho máximo (MB)"
            enabled: dlg.controller.state !== "working"
        }
        TextField {
            id: sizeField
            objectName: "exportSizeMb"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            visible: sizeCheck.checked
            enabled: dlg.controller.state !== "working"
            placeholderText: "Ex.: 50 para um vídeo de até 50 MB"
            inputMethodHints: Qt.ImhFormattedNumbersOnly
        }
        Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            visible: sizeCheck.checked
            wrapMode: Text.Wrap
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            text: "O limite inclui vídeo e áudio (1 MB = 1.000.000 bytes). O arquivo pode ficar menor. Quanto menor o limite, maior a perda de qualidade."
        }
        Label { text: "Formato"; color: Theme.muted; font.pixelSize: Theme.fontXs }
        ComboBox {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Theme.controlHeight
            enabled: dlg.controller.state !== "working" && !dlg.controller.tvBoxMode
            model: (dlg.opts.containers || []).map(function (c) { return c.label; })
            displayText: dlg.controller.tvBoxMode ? "MP4" : currentText
            currentIndex: dlg.contIndex
            onActivated: (i) => dlg.contIndex = i
        }
        Label { text: "Resolução"; color: Theme.muted; font.pixelSize: Theme.fontXs }
        ComboBox {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Theme.controlHeight
            enabled: dlg.controller.state !== "working" && !dlg.controller.tvBoxMode
            model: (dlg.opts.resolutions || []).map(function (r) { return r.label; })
            displayText: dlg.controller.tvBoxMode ? "SD 480p (854×480)" : currentText
            currentIndex: Math.min(dlg.resIndex, count - 1)
            onActivated: (i) => dlg.resIndex = i
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 8
            Label { text: "FPS"; color: Theme.muted; font.pixelSize: Theme.fontXs }
            ComboBox {
                objectName: "exportFps"
                Layout.fillWidth: true
                Layout.minimumWidth: 60
                Layout.preferredWidth: 90
                Layout.preferredHeight: Theme.controlHeight
                enabled: dlg.controller.state !== "working" && !dlg.controller.tvBoxMode
                model: (dlg.opts.fps || []).map(function (f) { return String(f); })
                displayText: dlg.controller.tvBoxMode ? String(Math.min(30, dlg.opts.projectFps || 30)) : currentText
                currentIndex: Math.min(dlg.fpsIndex, count - 1)
                onActivated: (i) => dlg.fpsIndex = i
            }
            Label { text: "Encoder"; color: Theme.muted; font.pixelSize: Theme.fontXs }
            ComboBox {
                objectName: "exportEncoder"
                Layout.fillWidth: true
                Layout.minimumWidth: 100
                Layout.preferredWidth: 150
                Layout.preferredHeight: Theme.controlHeight
                enabled: dlg.controller.state !== "working"
                model: dlg.opts.nvencAvailable ? ["CPU", "NVIDIA NVENC"] : ["CPU"]
                currentIndex: dlg.encIndex
                onActivated: (i) => dlg.encIndex = i
            }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.muted
            visible: !dlg.controller.encoderStatus.available
            text: dlg.controller.encoderStatus.reason || ""
        }
        PvsButton {
            text: "Verificar NVENC novamente"
            visible: !dlg.controller.encoderStatus.available
            enabled: dlg.controller.state !== "working" && dlg.controller.encoderStatus.state !== "checking"
            onClicked: dlg.controller.refreshEncoderAvailability()
        }
        Label {
            text: "Destino (vazio = pasta exports do projeto)"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            wrapMode: Text.Wrap
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 8
            TextField {
                id: outField
                objectName: "exportOutputDirectory"
                Layout.fillWidth: true
                Layout.minimumWidth: 100
                Layout.preferredHeight: Theme.controlHeight
                placeholderText: "C:/Videos"
                enabled: dlg.controller.state !== "working"
            }
            PvsButton {
                objectName: "exportChooseDirectory"
                text: "…"
                enabled: dlg.controller.state !== "working"
                onClicked: folderDialog.open()
            }
        }
        FolderDialog {
            id: folderDialog
            title: "Pasta de destino"
            onAccepted: outField.text = dlg.controller.outputDirectoryPath(selectedFolder)
        }

        // Item 364: exporta SÓ a regiao In/Out da timeline no lugar da
        // sequencia inteira. Sem regiao marcada a opcao fica fora de alcance
        // (o core recusaria com REGION_EMPTY) e o texto ensina o atalho.
        CheckBox {
            id: regionChk
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: dlg.temRegiao
                  ? "Somente a região In/Out — " + dlg.formatarTempo(dlg.regiao["in"])
                    + " → " + dlg.formatarTempo(dlg.regiao["out"])
                  : "Somente a região In/Out — marque In/Out na timeline (I/O)"
            checked: dlg.controller.regionOnly
            enabled: dlg.controller.state !== "working" && dlg.temRegiao
            onToggled: dlg.controller.setRegionOnly(checked)
        }

        CheckBox {
            objectName: "exportIncludeAudio"
            Layout.fillWidth: true
            text: "Incluir áudio da mixagem"
            checked: dlg.controller.includeAudio
            enabled: dlg.controller.state !== "working"
            onToggled: dlg.controller.setIncludeAudio(checked)
        }
        ComboBox {
            objectName: "exportAudioChannels"
            Layout.fillWidth: true
            enabled: dlg.controller.state !== "working" && dlg.controller.includeAudio && !dlg.controller.tvBoxMode
            model: ["Canais conforme mixagem", "Mono", "Estéreo"]
            currentIndex: dlg.controller.tvBoxMode ? 2 : dlg.controller.audioChannels
            onActivated: (index) => dlg.controller.setAudioChannels(index)
        }
        // Item 125: queimar a legenda (faixa caption) no video exportado.
        CheckBox {
            objectName: "exportSelectionOnly"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: "Somente clipes selecionados (" + dlg.controller.selectionCount + ")"
            checked: dlg.controller.selectionOnly
            enabled: dlg.controller.state !== "working" && (dlg.controller.selectionCount > 0 || checked)
            onToggled: dlg.controller.setSelectionOnly(checked)
        }
        Label {
            visible: dlg.controller.selectionOnly
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.muted
            text: "Exporta os clipes selecionados do primeiro ao último, preservando intervalos. Inclua áudio e legendas que deseja levar."
        }
        CheckBox {
            id: burnChk
            objectName: "exportBurnCaptions"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: "Queimar legendas no vídeo"
            checked: dlg.controller.burnCaptions
            enabled: dlg.controller.state !== "working"
            onToggled: dlg.controller.setBurnCaptions(checked)
        }
        // Item 126: gravar tambem um arquivo de legenda ao lado do video.
        RowLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 8
            Label {
                text: "Arquivo de legenda"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
            ComboBox {
                id: sidecarBox
                objectName: "exportCaptionSidecar"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredHeight: Theme.controlHeight
                enabled: dlg.controller.state !== "working"
                model: ["Nenhum", "SRT", "VTT", "ASS", "SSA"]
                currentIndex: {
                    var atual = dlg.controller.captionSidecar;
                    if (atual === "") return 0;
                    var i = model.indexOf(atual.toUpperCase());
                    return i >= 0 ? i : 0;
                }
                onActivated: dlg.controller.setCaptionSidecar(
                    currentIndex === 0 ? "" : currentText.toLowerCase())
            }
        }

        CheckBox {
            objectName: "exportSmartRendering"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: "Smart Rendering — reutilizar trechos sem perdas"
            checked: dlg.controller.smartRendering
            enabled: dlg.controller.state !== "working"
            onToggled: dlg.controller.setSmartRendering(checked)
        }
        Label {
            visible: dlg.controller.smartRendering
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.muted
            text: "Verifica arquivos por hash e usa o limite de cache. CPU, sequência inteira, FPS inteiro e ao menos 8 s; outras combinações usam render integral. O primeiro preparo pode ser mais lento."
        }
        Label {
            objectName: "exportPlanSummary"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: dlg.exportPlan.ok ? Theme.text : Theme.red
            text: dlg.exportPlan.summary || ""
        }
        ProgressBar {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            visible: dlg.controller.state === "working" || dlg.controller.state === "done"
            from: 0; to: 100
            value: dlg.controller.progress
        }
        Label {
            text: dlg.controller.message
            visible: dlg.controller.message !== ""
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        Label {
            id: errLabel
            visible: text !== ""
            color: Theme.red
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        Label {
            visible: dlg.controller.state === "done" && dlg.controller.outputPath !== ""
            text: dlg.controller.outputPath
            color: Theme.green
            font.pixelSize: Theme.fontXs
            wrapMode: Text.WrapAnywhere
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }

        Item { Layout.fillHeight: true }

        Label {
            objectName: "exportRetrySummary"
            visible: dlg.controller.canRetryWithCpu
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: Theme.text
            text: {
                var revision = dlg.controller.planRevision;
                return "Repetir com CPU usará o pedido anterior:\n" + dlg.controller.retrySummary;
            }
        }

        Flow {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 8
            PvsButton {
                text: "Abrir MP4"
                visible: dlg.controller.state === "done"
                onClicked: dlg.controller.openOutput()
            }
            PvsButton {
                text: "Revelar"
                visible: dlg.controller.state === "done"
                onClicked: dlg.controller.revealOutput()
            }
            PvsButton {
                text: "Cancelar"
                variant: "ghost"
                visible: dlg.controller.state === "working"
                onClicked: dlg.controller.cancelExport()
            }
            PvsButton {
                objectName: "retryExportWithCpu"
                text: "Repetir com CPU (pedido anterior)"
                visible: dlg.controller.canRetryWithCpu
                onClicked: dlg.controller.retryWithCpu()
            }
            PvsButton {
                objectName: "startExportButton"
                text: "Exportar"
                variant: "primary"
                enabled: dlg.controller.state !== "working" && dlg.exportPlan.ok
                onClicked: {
                    errLabel.text = "";
                    var sizeMb = sizeCheck.checked ? Number(sizeField.text.replace(",", ".")) : 0;
                    if (sizeCheck.checked && (!isFinite(sizeMb) || sizeMb <= 0)) {
                        errLabel.text = "Informe um tamanho maior que zero, em MB.";
                        return;
                    }
                    var res = (dlg.opts.resolutions || [])[dlg.resIndex] || { id: "source" };
                    var cont = (dlg.opts.containers || [])[dlg.contIndex] || { id: "mp4" };
                    var fpsList = dlg.opts.fps || [30.0];
                    dlg.controller.startExport(
                        res.id,
                        cont.id,
                        dlg.encIndex === 1 ? "nvenc" : "cpu",
                        fpsList[dlg.fpsIndex] || 30.0,
                        outField.text,
                        ((dlg.opts.compressions || [])[dlg.compressionIndex] || {id: "original"}).id,
                        sizeMb
                    );
                }
            }
        }
    }
    }
}
