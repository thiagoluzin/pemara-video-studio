import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Legendas / transcricao (FASE 17): Whisper local (CPU int8).
// Transcrever = so texto; Criar legendas = clipes na timeline.
// Clique num trecho para ir ate ele (timeline.setPlayhead no Main).
Dialog {
    id: capDlg
    required property var controller
    // Timeline opcional: habilita "excluir da timeline" (item 24). Sem ela
    // o dialogo e so leitura + busca + ir-ate.
    property var timeline: null
    title: "Legendas e transcrição"
    modal: true
    standardButtons: Dialog.Close
    width: 500
    height: 560
    padding: Theme.pad

    property var assets: []
    property int assetIndex: 0
    // Paper Edit: indice do segmento -> marcado. Reatribuido a cada toggle
    // (mutar objeto nao notifica binding).
    property var paperSel: ({})
    // Item 121: estilo das legendas editado no painel (copia local do mapa).
    property var styleObj: ({})

    function linhasMarcadas() {
        var modelo = searchField.text.trim() !== ""
            ? capDlg.controller.searchResults : capDlg.controller.transcript;
        var saida = [];
        for (var i = 0; i < modelo.length; i++) {
            if (capDlg.paperSel[i])
                saida.push({start: modelo[i].start, end: modelo[i].end});
        }
        return saida;
    }

    // Lista exibida: busca > traducao (quando ligada) > original.
    function modeloLista() {
        if (searchField.text.trim() !== "")
            return capDlg.controller.searchResults;
        if (capDlg.controller.showTranslated && capDlg.controller.translation.length > 0)
            return capDlg.controller.translation;
        return capDlg.controller.transcript;
    }

    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.line
    }

    onOpened: {
        capDlg.assets = capDlg.controller.transcribableAssets();
        capDlg.assetIndex = 0;
        // Item 121: carrega o estilo padrao do projeto no painel.
        capDlg.styleObj = capDlg.controller.getDefaultCaptionStyle();
        var st = capDlg.controller.whisperStatus();
        readyLabel.text = st.ready
            ? ("Whisper local pronto (" + st.model + ")")
            : "Modelo Whisper indisponível — rode o provisionamento.";
        readyLabel.color = st.ready ? Theme.green : Theme.yellow;
    }

    ScrollView {
        id: dlgScroll
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: dlgScroll.width
            spacing: 10

        // O titulo ja vem do cabecalho padrao do Dialog: nao repetir aqui.
        Label {
            id: readyLabel
            color: Theme.yellow
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            text: "Fonte"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        ComboBox {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeight
            enabled: capDlg.controller.state !== "working"
            model: capDlg.assets.map(function (a) { return a.name; })
            currentIndex: Math.min(capDlg.assetIndex, count - 1)
            onActivated: (i) => capDlg.assetIndex = i
        }
        Label {
            text: "Quebra"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        // Item 120: "Frases" cria um clipe por segmento; "Palavras" cria um
        // clipe por palavra (karaoke), usando os timestamps por palavra.
        ComboBox {
            id: granBox
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeight
            enabled: capDlg.controller.state !== "working"
            model: ["Frases", "Palavras (karaoke)"]
            currentIndex: capDlg.controller.granularity === "word" ? 1 : 0
            onActivated: capDlg.controller.setGranularity(
                currentIndex === 1 ? "word" : "segment")
        }
        RowLayout {
            spacing: 8
            PvsButton {
                text: "Transcrever"
                enabled: capDlg.controller.state !== "working"
                onClicked: {
                    var a = capDlg.assets[capDlg.assetIndex] || { assetId: "" };
                    capDlg.controller.startTranscription(a.assetId);
                }
            }
            PvsButton {
                text: "Criar legendas"
                variant: "primary"
                enabled: capDlg.controller.state !== "working"
                onClicked: {
                    var a = capDlg.assets[capDlg.assetIndex] || { assetId: "" };
                    capDlg.controller.createCaptions(a.assetId);
                }
            }
            PvsButton {
                text: "Cancelar"
                variant: "ghost"
                visible: capDlg.controller.state === "working"
                onClicked: capDlg.controller.cancelTranscription()
            }
            PvsButton {
                id: btImportar
                text: "Importar…"
                variant: "ghost"
                enabled: capDlg.controller.state !== "working"
                ToolTip.text: "Importar legenda SRT, VTT, ASS ou SSA"
                ToolTip.visible: btImportar.hovered
                onClicked: importDialog.open()
            }
            PvsButton {
                text: "Exportar…"
                variant: "ghost"
                enabled: capDlg.controller.state !== "working"
                ToolTip.text: "Exportar as legendas em SRT, VTT, ASS ou SSA"
                onClicked: exportDialog.open()
            }
        }
        ProgressBar {
            Layout.fillWidth: true
            visible: capDlg.controller.state === "working"
            from: 0; to: 100
            value: capDlg.controller.progress
        }
        Label {
            text: capDlg.controller.message
            visible: capDlg.controller.message !== ""
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        RowLayout {
            spacing: 8
            TextField {
                id: searchField
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeight
                placeholderText: "Buscar frase…"
                onAccepted: capDlg.controller.searchPhrase(text)
            }
            PvsButton {
                text: "Buscar"
                onClicked: capDlg.controller.searchPhrase(searchField.text)
            }
        }
        PvsButton {
            objectName: "loadSavedTranscript"
            text: "Carregar transcrição salva para revisão"
            Layout.fillWidth: true
            enabled: capDlg.controller.state !== "working"
            onClicked: {
                var a = capDlg.assets[capDlg.assetIndex] || {assetId: ""};
                capDlg.controller.loadTranscript(a.assetId);
            }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: capDlg.controller.transcriptSource.source === "project"
                  ? "Revisão usa os tempos do Programa transcrito. Aplicar conserva a colocação na sequência ativa e não transcreve novamente."
                  : "Revisão usa os tempos do arquivo original. Aplicar não transcreve novamente e adiciona legendas na sequência ativa."
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
        RowLayout {
            Layout.fillWidth: true
            Label { text: capDlg.controller.transcriptSource.source === "project" ? "Deslocamento no Programa (s)" : "Início na sequência (s)"; color: Theme.text }
            TextField {
                id: reviewedOffset
                objectName: "reviewedCaptionOffset"
                Layout.fillWidth: true
                text: "0"
                validator: DoubleValidator { bottom: 0; decimals: 3; locale: "C" }
            }
            PvsButton {
                objectName: "applyReviewedTranscript"
                text: "Aplicar revisada"
                enabled: capDlg.controller.state !== "working" && reviewedOffset.acceptableInput
                         && (capDlg.controller.transcriptSource.source === "asset" || capDlg.controller.transcriptSource.source === "project")
                onClicked: capDlg.controller.applyReviewedTranscript(Number(reviewedOffset.text))
            }
        }
        // Paper Edit (item 25): marca linhas e monta a sequencia no playhead.
        // So para transcricao de asset (tempo de arquivo -> clipes).
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: capDlg.timeline !== null
                     && capDlg.controller.transcriptSource.source === "asset"
                     && capDlg.controller.transcriptSource.assetId !== ""
            Label {
                text: capDlg.linhasMarcadas().length + " linha(s)"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
                Layout.fillWidth: true
            }
            PvsButton {
                id: btPaper
                text: "Criar sequência"
                small: true
                variant: "primary"
                enabled: capDlg.linhasMarcadas().length > 0
                ToolTip.text: "Monta as linhas marcadas em sequência no playhead"
                ToolTip.visible: btPaper.hovered
                onClicked: {
                    var faixas = capDlg.linhasMarcadas();
                    capDlg.timeline.paperEditAssemble(
                        capDlg.controller.transcriptSource.assetId,
                        faixas, capDlg.timeline.playhead);
                    capDlg.paperSel = ({});
                }
            }
        }
        // Fillers (item 26): muletas com tempo + remocao unitaria ou total.
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: capDlg.timeline !== null
                     && capDlg.controller.transcriptSource.source === "asset"
                     && capDlg.controller.transcriptSource.assetId !== ""
            Label {
                text: capDlg.controller.fillers.length + " muleta(s)"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
                Layout.fillWidth: true
            }
            PvsButton {
                id: btFillers
                text: "Detectar muletas"
                small: true
                ToolTip.text: "Lista é, tipo, né… com o tempo de cada uma"
                ToolTip.visible: btFillers.hovered
                onClicked: capDlg.controller.detectFillers(
                    capDlg.controller.transcriptSource.assetId, "")
            }
            PvsButton {
                id: btFillersTudo
                text: "Remover todas"
                small: true
                variant: "danger"
                enabled: capDlg.controller.fillers.length > 0
                ToolTip.text: "Extrai todas as muletas da timeline (com ripple)"
                ToolTip.visible: btFillersTudo.hovered
                onClicked: capDlg.timeline.removeTranscriptRanges(
                    capDlg.controller.transcriptSource.assetId,
                    capDlg.controller.fillers)
            }
        }
        // Silencio (item 27): minimo + respiro, detectar e remover com ripple.
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: capDlg.timeline !== null
                     && capDlg.controller.transcriptSource.source === "asset"
                     && capDlg.controller.transcriptSource.assetId !== ""
            Label {
                text: "Silêncio ≥"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
            }
            SpinBox {
                id: spinSilMin
                Layout.preferredWidth: 90
                from: 2; to: 50; stepSize: 1; value: 8
                editable: true
                textFromValue: function (v) { return (v / 10).toFixed(1) + "s"; }
                valueFromText: function (t) { return Math.round(parseFloat(t) * 10); }
            }
            Label {
                text: "respiro"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
            }
            SpinBox {
                id: spinSilPad
                Layout.preferredWidth: 90
                from: 0; to: 10; stepSize: 1; value: 2
                editable: true
                textFromValue: function (v) { return (v / 10).toFixed(1) + "s"; }
                valueFromText: function (t) { return Math.round(parseFloat(t) * 10); }
            }
            PvsButton {
                id: btSilDetect
                text: capDlg.controller.silenceBusy ? "Ouvindo…" : "Detectar"
                small: true
                enabled: !capDlg.controller.silenceBusy
                ToolTip.text: "Acha pausas longas no áudio"
                ToolTip.visible: btSilDetect.hovered
                onClicked: capDlg.controller.detectSilences(
                    capDlg.controller.transcriptSource.assetId, spinSilMin.value / 10)
            }
            PvsButton {
                id: btSilRemove
                text: "Remover (" + capDlg.controller.silences.length + ")"
                small: true
                variant: "danger"
                enabled: capDlg.controller.silences.length > 0
                ToolTip.text: "Extrai as pausas da timeline (com ripple)"
                ToolTip.visible: btSilRemove.hovered
                onClicked: capDlg.timeline.removeSilences(
                    capDlg.controller.transcriptSource.assetId,
                    capDlg.controller.silences,
                    spinSilPad.value / 10, spinSilPad.value / 10)
            }
        }
        // Traducao (item 29): LLM local traduz, a lista alterna original e
        // traduzido (os tempos sao os mesmos, entao excluir/paper valem).
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: capDlg.controller.transcript.length > 0
            ComboBox {
                id: idiomaBox
                Layout.preferredWidth: 130
                Layout.preferredHeight: Theme.controlHeight
                model: ["en", "es", "fr", "de", "it", "ja", "pt"]
                currentIndex: 0
                ToolTip.text: "Idioma alvo da tradução"
                ToolTip.visible: idiomaBox.hovered
            }
            PvsButton {
                id: btTraduzir
                text: capDlg.controller.translationBusy ? "Traduzindo…" : "Traduzir"
                small: true
                enabled: !capDlg.controller.translationBusy
                         && capDlg.controller.transcriptSource.assetId !== ""
                ToolTip.text: "Traduz via modelo local (pode levar minutos)"
                ToolTip.visible: btTraduzir.hovered
                onClicked: capDlg.controller.translateTranscript(
                    capDlg.controller.transcriptSource.assetId, idiomaBox.currentText)
            }
            PvsButton {
                id: btVerTrad
                text: capDlg.controller.showTranslated ? "Ver original" : "Ver tradução"
                small: true
                variant: "ghost"
                enabled: capDlg.controller.translation.length > 0
                ToolTip.text: "Alterna o texto exibido na lista"
                ToolTip.visible: btVerTrad.hovered
                onClicked: capDlg.controller.setShowTranslated(
                    !capDlg.controller.showTranslated)
            }
        }
        // Estilo das legendas (item 121): fonte, tamanho, posicao, area
        // segura, fundo, contorno e animacao. Aplicado a todas as legendas.
        Label {
            text: "Estilo das legendas"
            color: Theme.text
            font.pixelSize: Theme.fontSm
            font.bold: true
        }
        RowLayout {
            spacing: 8
            Label { text: "Fonte"; color: Theme.muted; font.pixelSize: Theme.fontXs; Layout.preferredWidth: 72 }
            ComboBox {
                id: fonteBox
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeight
                model: ["Arial", "Verdana", "Times New Roman", "Georgia",
                        "Courier New", "Tahoma", "Trebuchet MS",
                        "Comic Sans MS", "Segoe UI"]
                currentIndex: Math.max(0, model.indexOf(capDlg.styleObj.font || "Arial"))
                onActivated: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.font = currentText;
                    capDlg.styleObj = c;
                }
            }
        }
        RowLayout {
            spacing: 8
            Label { text: "Tamanho"; color: Theme.muted; font.pixelSize: Theme.fontXs; Layout.preferredWidth: 72 }
            PvsSlider {
                id: tamSlider
                Layout.fillWidth: true
                from: 20; to: 250; stepSize: 1
                value: Math.round((capDlg.styleObj.fontSize || 0.055) * 1000)
                onMoved: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.fontSize = value / 1000;
                    capDlg.styleObj = c;
                }
            }
            Label {
                text: (Math.round((capDlg.styleObj.fontSize || 0.055) * 100) / 100).toFixed(0) + "%"
                color: Theme.muted; font.pixelSize: Theme.fontXs
                Layout.preferredWidth: 42
            }
        }
        RowLayout {
            spacing: 8
            Label { text: "Posição"; color: Theme.muted; font.pixelSize: Theme.fontXs; Layout.preferredWidth: 72 }
            ComboBox {
                id: posBox
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeight
                model: ["bottom", "center", "top"]
                currentIndex: Math.max(0, model.indexOf(capDlg.styleObj.position || "bottom"))
                onActivated: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.position = currentText;
                    capDlg.styleObj = c;
                }
            }
        }
        RowLayout {
            spacing: 8
            CheckBox {
                id: safeChk
                text: "Área segura"; checked: !!capDlg.styleObj.safeArea
                onToggled: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.safeArea = checked;
                    capDlg.styleObj = c;
                }
            }
            CheckBox {
                id: bgChk
                text: "Fundo"; checked: !!capDlg.styleObj.background
                onToggled: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.background = checked;
                    capDlg.styleObj = c;
                }
            }
        }
        RowLayout {
            spacing: 8
            Label { text: "Contorno"; color: Theme.muted; font.pixelSize: Theme.fontXs; Layout.preferredWidth: 72 }
            PvsSlider {
                id: strokeSlider
                Layout.fillWidth: true
                from: 0; to: 20; stepSize: 1
                value: capDlg.styleObj.strokeWidth || 0
                onMoved: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.strokeWidth = value;
                    capDlg.styleObj = c;
                }
            }
            Label {
                text: "" + (capDlg.styleObj.strokeWidth || 0)
                color: Theme.muted; font.pixelSize: Theme.fontXs
                Layout.preferredWidth: 42
            }
        }
        RowLayout {
            spacing: 8
            Label { text: "Animação"; color: Theme.muted; font.pixelSize: Theme.fontXs; Layout.preferredWidth: 72 }
            ComboBox {
                id: animBox
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeight
                model: ["none", "fade", "slide", "pop"]
                currentIndex: Math.max(0, model.indexOf(capDlg.styleObj.animation || "none"))
                onActivated: {
                    var c = Object.assign({}, capDlg.styleObj);
                    c.animation = currentText;
                    capDlg.styleObj = c;
                }
            }
        }
        PvsButton {
            objectName: "applyAllCaptionStyles"
            text: "Aplicar a todas as legendas"
            variant: "primary"
            Layout.fillWidth: true
            onClicked: {
                capDlg.controller.applyCaptionStyle(capDlg.styleObj);
            }
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(110, count * 30)
            visible: capDlg.controller.fillers.length > 0
            clip: true
            spacing: 2
            model: capDlg.controller.fillers
            delegate: Rectangle {
                width: ListView.view.width
                height: 28
                color: "transparent"
                radius: Theme.radiusXs
                border.width: 1
                border.color: Theme.lineSoft
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 4
                    spacing: 6
                    Label {
                        Layout.fillWidth: true
                        text: fmtT(modelData.start) + "  “" + modelData.text + "”"
                        color: Theme.yellow
                        font.pixelSize: Theme.fontSm
                        elide: Text.ElideRight
                    }
                    PvsButton {
                        text: "Remover"
                        small: true
                        variant: "ghost"
                        onClicked: capDlg.timeline.deleteTranscriptRange(
                            capDlg.controller.transcriptSource.assetId,
                            modelData.start, modelData.end)
                    }
                }
            }
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 4
            model: capDlg.modeloLista()
            delegate: Rectangle {
                width: ListView.view.width
                color: "transparent"
                radius: Theme.radiusXs
                border.width: 1
                border.color: Theme.lineSoft
                implicitHeight: linha.implicitHeight + 12
                RowLayout {
                    id: linha
                    anchors.fill: parent
                    anchors.margins: 6
                    spacing: 6
                    CheckBox {
                        visible: capDlg.timeline !== null
                                 && capDlg.controller.transcriptSource.source === "asset"
                        checked: !!capDlg.paperSel[index]
                        onToggled: {
                            var copia = Object.assign({}, capDlg.paperSel);
                            copia[index] = checked;
                            capDlg.paperSel = copia;
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: fmtT(modelData.start) + "  " + modelData.text
                        color: Theme.text
                        wrapMode: Text.Wrap
                        font.pixelSize: Theme.fontSm
                    }
                    PvsButton {
                        objectName: "gotoTranscriptSegment_" + index
                        text: "→"
                        small: true
                        variant: "ghost"
                        onClicked: capDlg.controller.gotoPhrase(modelData.start)
                    }
                    PvsButton {
                        objectName: "reviewTranscriptSegment_" + index
                        text: "Corrigir"
                        small: true
                        visible: searchField.text.trim() === "" && !capDlg.controller.showTranslated
                                 && (capDlg.controller.transcriptSource.source === "asset" || capDlg.controller.transcriptSource.source === "project")
                                 && (modelData.words || []).length > 0
                        onClicked: {
                            wordReview.draft = capDlg.controller.beginTranscriptWordEdit(index);
                            if (wordReview.draft.token) wordReview.open();
                        }
                    }
                    // Edicao por texto (item 24): exclui o trecho da
                    // timeline com ripple. Origem asset mapeia fonte para
                    // timeline; origem timeline ja esta em tempo final.
                    PvsButton {
                        id: btExcluirTrecho
                        objectName: "deleteTranscriptSegment_" + index
                        text: "✕"
                        small: true
                        variant: "ghost"
                        visible: capDlg.timeline !== null
                                 && (capDlg.controller.transcriptSource.source === "asset"
                                     || capDlg.controller.transcriptSource.source === "project")
                        ToolTip.text: "Excluir este trecho da timeline (com ripple)"
                        ToolTip.visible: btExcluirTrecho.hovered
                        onClicked: {
                            var origem = capDlg.controller.transcriptSource;
                            if (origem.source === "asset" && origem.assetId !== "")
                                capDlg.controller.deleteAssetPhrase(modelData.start, modelData.end);
                            else if (origem.source === "project")
                                capDlg.controller.deleteProgramPhrase(modelData.start, modelData.end);
                        }
                    }
                }
            }
            Label {
                visible: capDlg.controller.transcript.length === 0 && capDlg.controller.state !== "working"
                anchors.centerIn: parent
                text: "Transcreva para ver os trechos"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
            }
        }
    }
    }

    function fmtT(s) {
        var m = Math.floor(s / 60);
        var sec = (s % 60).toFixed(1);
        return m + ":" + (sec < 10 ? "0" + sec : sec);
    }

    Dialog {
        id: wordReview
        objectName: "transcriptWordReview"
        property var draft: ({})
        title: wordReview.draft.clock === "project" ? "Corrigir palavra — Programa (s; mín. 0,010)" : "Corrigir palavra — fonte (s; mín. 0,010)"
        width: Math.min(440, capDlg.width - 20)
        modal: true
        standardButtons: Dialog.Cancel
        function selectWord() {
            var w = (draft.words || [])[wordChoice.currentIndex];
            if (!w) return;
            reviewedWord.text = w.text;
            reviewedStart.text = Number(w.start).toFixed(3);
            reviewedEnd.text = Number(w.end).toFixed(3);
        }
        onOpened: { wordChoice.currentIndex = 0; selectWord(); }
        ColumnLayout {
            anchors.fill: parent
            ComboBox {
                id: wordChoice
                objectName: "reviewedWordChoice"
                Layout.fillWidth: true
                model: wordReview.draft.words || []
                textRole: "text"
                onActivated: wordReview.selectWord()
            }
            TextField {
                id: reviewedWord
                objectName: "reviewedWordText"
                Layout.fillWidth: true
                placeholderText: "Palavra corrigida"
                maximumLength: 200
            }
            Label { text: "Início (s)" }
            TextField {
                id: reviewedStart
                objectName: "reviewedWordStart"
                Layout.fillWidth: true
                validator: DoubleValidator { bottom: 0; decimals: 3; locale: "C" }
            }
            Label { text: "Fim (s)" }
            TextField {
                id: reviewedEnd
                objectName: "reviewedWordEnd"
                Layout.fillWidth: true
                validator: DoubleValidator { bottom: 0; decimals: 3; locale: "C" }
            }
            PvsButton {
                objectName: "saveReviewedWord"
                text: "Salvar correção"
                enabled: reviewedWord.text.trim() !== "" && reviewedStart.acceptableInput && reviewedEnd.acceptableInput
                onClicked: if (capDlg.controller.saveTranscriptWord(wordReview.draft.token,
                    wordChoice.currentIndex, reviewedWord.text, Number(reviewedStart.text), Number(reviewedEnd.text)))
                    wordReview.close();
            }
        }
    }

    // Item 123: importar legendas prontas (SRT/VTT/ASS/SSA) para a faixa
    // de legendas, substituindo as legendas automaticas existentes.
    FileDialog {
        id: importDialog
        title: "Importar legenda"
        fileMode: FileDialog.OpenFile
        nameFilters: [
            "Legendas (*.srt *.vtt *.ass *.ssa)",
            "SRT (*.srt)",
            "VTT (*.vtt)",
            "ASS/SSA (*.ass *.ssa)",
            "Todos (*)"
        ]
        onAccepted: capDlg.controller.importCaptionFile(selectedFile)
    }

    // Item 124: exportar as legendas do projeto no formato da extensao.
    FileDialog {
        id: exportDialog
        title: "Exportar legendas"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "srt"
        nameFilters: [
            "SRT (*.srt)",
            "VTT (*.vtt)",
            "ASS (*.ass)",
            "SSA (*.ssa)",
            "Todos (*)"
        ]
        onAccepted: capDlg.controller.exportCaptionFile(selectedFile)
    }
}
