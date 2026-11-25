import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ScrollView {
    id: panel
    property var controller: null
    property var media: null
    property var timeline: null
    property var player: null
    property string referenceUrl: ""
    property bool registering: false
    property int knownProfileCount: 0
    readonly property bool working: controller ? controller.busy : false
    readonly property string outputId: controller ? controller.resultAssetId : ""
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    onVisibleChanged: if (visible && controller) controller.refresh()

    function loadSelectedProfile() {
        if (!cloneReferenceText || !cloneReferenceVerified) return;
        var rows = panel.controller ? panel.controller.profiles : [];
        var info = cloneProfile.currentIndex >= 0 && cloneProfile.currentIndex < rows.length
                ? rows[cloneProfile.currentIndex] : null;
        cloneReferenceText.text = info ? String(info.referenceText || "") : "";
        cloneReferenceVerified.checked = !!info && !!info.referenceTextVerified;
        if (selectedProfileName) selectedProfileName.text = info ? String(info.name || "") : "";
    }

    Connections {
        target: panel.controller
        function onStateChanged() {
            var count = panel.controller ? panel.controller.profiles.length : 0;
            if (count > panel.knownProfileCount) panel.registering = false;
            panel.knownProfileCount = count;
        }
        function onReferenceTextReady(text) {
            referenceTranscript.text = text;
            referenceVerified.checked = false;
        }
        function onRecordingReady(assetId, atSeconds) {
            if (panel.timeline) panel.timeline.addRecordedTake(assetId, atSeconds);
        }
    }

    FileDialog {
        id: narrationSaveDialog
        objectName: "voiceSaveWavDialog"
        title: "Salvar narração WAV"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Áudio WAV (*.wav)"]
        defaultSuffix: "wav"
        property string resultProjectId: ""
        property string resultAssetId: ""
        // SaveFile confirms replacement before emitting accepted.
        onAccepted: if (panel.controller && !panel.working && panel.outputId !== ""
                        && panel.controller.projectId === resultProjectId
                        && panel.outputId === resultAssetId)
            panel.controller.saveNarration(selectedFile.toString(), true)
    }

    Dialog {
        id: archiveProfileDialog
        objectName: "voiceArchiveProfileDialog"
        title: "Arquivar perfil de voz?"
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        property string profileId: ""
        property int profileRevision: 1
        Label { text: "O perfil sai da lista. As amostras e narrações existentes serão preservadas."; wrapMode: Text.WordWrap; width: 310 }
        onAccepted: if (panel.controller) panel.controller.archiveProfile(profileId, profileRevision, true)
    }

    FileDialog {
        id: referenceDialog
        title: "Selecionar referência de voz brasileira"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Áudio ou vídeo (*.wav *.mp3 *.flac *.m4a *.ogg *.opus *.mp4 *.mov *.mkv)"]
        onAccepted: {
            panel.referenceUrl = selectedFile.toString();
            referenceTranscript.text = "";
            referenceVerified.checked = false;
        }
    }

    ColumnLayout {
        width: panel.availableWidth
        spacing: 12

        Label {
            text: "PEMARA Voice"
            font.pixelSize: Theme.fontLg
            font.bold: true
            color: Theme.text
        }
        RecordingPanel {
            objectName: "recordingPanel"
            Layout.fillWidth: true
            controller: panel.controller ? panel.controller.recording : null
            timeline: panel.timeline
            allowStart: !panel.working
        }
        Label {
            Layout.fillWidth: true
            text: "Voz local · Português brasileiro"
            color: Theme.accent2
            wrapMode: Text.WordWrap
        }
        PvsButton {
            objectName: "voiceRefresh"
            text: "Atualizar vozes"
            enabled: panel.controller && !panel.working
            onClicked: panel.controller.refresh()
        }

        Label { text: "Perfis de voz"; color: Theme.text; font.bold: true }
        PvsButton {
            objectName: "voiceNewProfile"
            text: panel.registering ? "Fechar cadastro" : "Cadastrar outra voz"
            visible: panel.controller && panel.controller.profiles.length > 0
            enabled: !panel.working
            onClicked: panel.registering = !panel.registering
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: panel.registering || !panel.controller || panel.controller.profiles.length === 0
            spacing: 10
        Label {
            Layout.fillWidth: true
            text: "Cadastre uma amostra limpa da pessoa escolhida, falando em português brasileiro."
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        TextField {
            id: voiceName
            objectName: "voiceProfileName"
            Layout.fillWidth: true
            placeholderText: "Nome da voz"
            maximumLength: 120
            enabled: !panel.working
        }
        PvsButton {
            objectName: "voiceChooseReference"
            text: "Selecionar amostra"
            enabled: !panel.working
            onClicked: referenceDialog.open()
        }
        Label {
            Layout.fillWidth: true
            text: panel.referenceUrl ? decodeURIComponent(panel.referenceUrl.split("/").pop()) : "Nenhuma amostra selecionada"
            color: Theme.muted
            elide: Text.ElideMiddle
        }
        CheckBox {
            id: consent
            objectName: "voiceConsent"
            Layout.fillWidth: true
            enabled: !panel.working
            contentItem: Label {
                leftPadding: consent.indicator.width + consent.spacing
                text: "Tenho autorização para usar esta voz e a amostra está em PT-BR."
                color: Theme.text
                wrapMode: Text.WordWrap
            }
        }
        PvsButton {
            objectName: "voiceTranscribeReference"
            text: "Transcrever amostra"
            enabled: panel.controller && !panel.working && panel.referenceUrl.length > 0
            onClicked: panel.controller.transcribeReferenceSegment(panel.referenceUrl,
                Number.fromLocaleString(Qt.locale(), referenceStart.text || "0"),
                referenceEnd.text.trim() ? Number.fromLocaleString(Qt.locale(), referenceEnd.text) : 0,
                referenceAudioStream.value - 1)
        }
        Label { text: "Trecho da referência (3 a 30 segundos)"; color: Theme.muted }
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: referenceStart
                objectName: "voiceReferenceStart"
                Layout.fillWidth: true
                text: "0"
                placeholderText: "Início em segundos"
                validator: DoubleValidator { bottom: 0; notation: DoubleValidator.StandardNotation }
                enabled: !panel.working
                onTextChanged: { if (referenceVerified) referenceVerified.checked = false; if (referenceTranscript) referenceTranscript.clear(); }
            }
            TextField {
                id: referenceEnd
                objectName: "voiceReferenceEnd"
                Layout.fillWidth: true
                placeholderText: "Fim (vazio: até 30 s)"
                validator: DoubleValidator { bottom: 0; notation: DoubleValidator.StandardNotation }
                enabled: !panel.working
                onTextChanged: { if (referenceVerified) referenceVerified.checked = false; if (referenceTranscript) referenceTranscript.clear(); }
            }
        }
        SpinBox {
            id: referenceAudioStream
            objectName: "voiceReferenceAudioStream"
            from: 1; to: 256; value: 1
            enabled: !panel.working
            textFromValue: function(value) { return "Faixa de áudio " + value; }
            onValueChanged: { if (referenceVerified) referenceVerified.checked = false; if (referenceTranscript) referenceTranscript.clear(); }
        }
        TextArea {
            id: referenceTranscript
            objectName: "voiceReferenceTranscript"
            Layout.fillWidth: true
            Layout.preferredHeight: 90
            placeholderText: "Texto falado na amostra. Transcreva e confira ou digite aqui."
            color: Theme.text
            wrapMode: TextEdit.Wrap
            selectByMouse: true
            enabled: !panel.working
            onTextChanged: if (referenceVerified) referenceVerified.checked = false
            background: Rectangle { color: Theme.surface2; radius: 6 }
        }
        CheckBox {
            id: referenceVerified
            objectName: "voiceReferenceVerified"
            text: "Conferi o texto com a amostra de voz."
            enabled: !panel.working && referenceTranscript.text.trim().length > 0
        }
        PvsButton {
            objectName: "voiceSaveProfile"
            text: "Cadastrar perfil de voz"
            enabled: panel.controller && !panel.working && consent.checked
                     && voiceName.text.trim().length > 0 && panel.referenceUrl.length > 0
                     && (referenceTranscript.text.trim().length === 0 || referenceVerified.checked)
            onClicked: {
                panel.controller.importProfileSegment(panel.referenceUrl,voiceName.text,consent.checked,
                    referenceTranscript.text,referenceVerified.checked,
                    Number.fromLocaleString(Qt.locale(), referenceStart.text || "0"),
                    referenceEnd.text.trim() ? Number.fromLocaleString(Qt.locale(), referenceEnd.text) : 0,
                    referenceAudioStream.value - 1);
            }
        }
        }
        Repeater {
            model: panel.controller ? panel.controller.profiles : []
            delegate: Label {
                required property var modelData
                Layout.fillWidth: true
                text: modelData.name + " · " + Number(modelData.duration || 0).toFixed(1) + " s"
                      + (modelData.locale === "pt-BR" ? " · PT-BR" : " · idioma não confirmado")
                color: Theme.text
                wrapMode: Text.WordWrap
            }
        }
        Label {
            objectName: "voiceCloneStatus"
            Layout.fillWidth: true
            text: panel.controller ? panel.controller.cloneMessage : ""
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        Label { text: "Voz do perfil"; color: Theme.text; font.bold: true }
        ComboBox {
            id: cloneProfile
            objectName: "voiceCloneProfileChoice"
            Layout.fillWidth: true
            model: panel.controller ? panel.controller.profiles : []
            textRole: "name"
            valueRole: "voiceProfileId"
            enabled: !panel.working && count > 0
            displayText: count > 0 ? currentText : "Cadastre um perfil para escolher a voz"
            onCurrentIndexChanged: panel.loadSelectedProfile()
            onModelChanged: panel.loadSelectedProfile()
        }
        TextField {
            id: selectedProfileName
            objectName: "voiceSelectedProfileName"
            Layout.fillWidth: true
            placeholderText: "Nome do perfil"
            maximumLength: 120
            enabled: !panel.working && cloneProfile.count > 0
        }
        TextArea {
            id: cloneReferenceText
            objectName: "voiceCloneReferenceText"
            Layout.fillWidth: true
            Layout.preferredHeight: 80
            placeholderText: "Transcrição da amostra do perfil selecionado"
            color: Theme.text
            wrapMode: TextEdit.Wrap
            selectByMouse: true
            enabled: !panel.working && cloneProfile.count > 0
            onTextChanged: if (cloneReferenceVerified) cloneReferenceVerified.checked = false
            background: Rectangle { color: Theme.surface2; radius: 6 }
        }
        CheckBox {
            id: cloneReferenceVerified
            objectName: "voiceCloneReferenceVerified"
            text: "Conferi a transcrição deste perfil."
            enabled: !panel.working && cloneReferenceText.text.trim().length > 0
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            PvsButton {
                objectName: "voiceUpdateProfile"
                text: "Salvar perfil e transcrição"
                enabled: panel.controller && !panel.working && cloneProfile.count > 0
                         && selectedProfileName.text.trim().length > 0
                         && cloneReferenceText.text.length <= 5000
                onClicked: {
                    var row = panel.controller.profiles[cloneProfile.currentIndex];
                    panel.controller.updateProfile(String(row.voiceProfileId), selectedProfileName.text,
                        cloneReferenceText.text, cloneReferenceVerified.checked, Number(row.profileRevision || 1));
                }
            }
            PvsButton {
                objectName: "voiceArchiveProfile"
                text: "Arquivar perfil"
                enabled: panel.controller && !panel.working && cloneProfile.count > 0
                onClicked: {
                    var row = panel.controller.profiles[cloneProfile.currentIndex];
                    archiveProfileDialog.profileId = String(row.voiceProfileId);
                    archiveProfileDialog.profileRevision = Number(row.profileRevision || 1);
                    archiveProfileDialog.open();
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.lineSoft }
        Label { text: "Converter a fala de um clipe"; color: Theme.text; font.bold: true }
        Label {
            Layout.fillWidth: true
            text: panel.controller ? panel.controller.conversionMessage : ""
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        CheckBox {
            id: conversionSingleSpeaker
            objectName: "voiceConversionSingleSpeaker"
            text: "O trecho selecionado tem uma pessoa falando."
            enabled: !panel.working
        }
        CheckBox {
            id: conversionBackground
            objectName: "voiceConversionPreserveBackground"
            text: "Separar a voz e preservar música e ambiente"
            checked: true
            enabled: !panel.working
        }
        PvsButton {
            objectName: "voiceConvertSelected"
            text: "Converter fala com este perfil"
            enabled: panel.controller && panel.controller.conversionReady && !panel.working
                     && panel.timeline && panel.timeline.selectedClipId !== ""
                     && cloneProfile.count > 0 && conversionSingleSpeaker.checked
            onClicked: panel.controller.convertSelectedClip(panel.timeline.selectedClipId,
                String(cloneProfile.currentValue),conversionBackground.checked,conversionSingleSpeaker.checked)
        }
        PvsButton {
            objectName: "voiceApplyConversion"
            text: "Aplicar voz convertida ao clipe"
            enabled: panel.controller && panel.controller.resultKind === "voice-conversion"
                     && !panel.working && panel.timeline && panel.timeline.selectedClipId !== ""
            onClicked: panel.timeline.applyConvertedVoice(panel.outputId,panel.timeline.selectedClipId)
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.lineSoft }
        Label { text: "Narração PT-BR"; color: Theme.text; font.bold: true }
        Label {
            Layout.fillWidth: true
            text: "Escreva o texto e gere com o perfil de voz selecionado."
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        ComboBox {
            id: systemVoice
            objectName: "voiceSystemChoice"
            Layout.fillWidth: true
            model: panel.controller ? panel.controller.systemVoices : []
            enabled: !panel.working && count > 0
            displayText: count > 0 ? currentText : "Nenhuma voz brasileira disponível neste contexto"
            visible: count > 0
        }
        TextArea {
            id: script
            objectName: "voiceScript"
            Layout.fillWidth: true
            Layout.preferredHeight: 140
            placeholderText: "Escreva sua narração em português brasileiro…"
            color: Theme.text
            wrapMode: TextEdit.Wrap
            selectByMouse: true
            enabled: !panel.working
            background: Rectangle { color: Theme.surface2; radius: 6 }
        }
        Label {
            Layout.fillWidth: true
            text: script.text.length + " / 5000 caracteres"
            color: script.text.length > 5000 ? Theme.red : Theme.muted
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            PvsButton {
                objectName: "voiceGenerateClonePreview"
                text: "Prévia com o perfil"
                enabled: panel.controller && panel.controller.cloneReady && panel.controller.projectId !== ""
                         && !panel.working && cloneProfile.count > 0 && cloneReferenceVerified.checked
                         && script.text.trim().length > 0 && script.text.length <= 5000
                onClicked: panel.controller.generateClone(script.text,String(cloneProfile.currentValue),
                    cloneReferenceText.text,cloneReferenceVerified.checked,"preview")
            }
            PvsButton {
                objectName: "voiceGenerateClone"
                text: "Gerar com o perfil"
                variant: "primary"
                enabled: panel.controller && panel.controller.cloneReady && panel.controller.projectId !== ""
                         && !panel.working && cloneProfile.count > 0 && cloneReferenceVerified.checked
                         && script.text.trim().length > 0 && script.text.length <= 5000
                onClicked: panel.controller.generateClone(script.text,String(cloneProfile.currentValue),
                    cloneReferenceText.text,cloneReferenceVerified.checked,"final")
            }
        }
        PvsButton {
            objectName: "voiceGenerateSystem"
            text: "Gerar com voz do Windows"
            visible: systemVoice.count > 0
            variant: "primary"
            enabled: panel.controller && panel.controller.projectId !== ""
                     && !panel.working && systemVoice.count > 0
                     && script.text.trim().length > 0 && script.text.length <= 5000
            onClicked: panel.controller.generateSystem(script.text, systemVoice.currentText)
        }
        ProgressBar {
            Layout.fillWidth: true
            visible: panel.working
            from: 0
            to: 100
            value: panel.controller ? panel.controller.progress : 0
            indeterminate: value === 0
        }
        PvsButton {
            objectName: "voiceCancel"
            text: "Cancelar geração"
            visible: panel.working
            enabled: panel.controller && panel.controller.canCancel
            onClicked: panel.controller.cancel()
        }
        Label {
            objectName: "voiceStatus"
            Layout.fillWidth: true
            text: panel.controller ? panel.controller.message : ""
            color: Theme.muted
            wrapMode: Text.WordWrap
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            PvsButton {
                objectName: "voiceListen"
                text: "Ouvir"
                enabled: panel.outputId !== "" && panel.media && panel.player
                onClicked: panel.player.playFile(panel.media.assetPath(panel.controller.resultPreviewAssetId))
            }
            PvsButton {
                objectName: "voiceSaveWav"
                text: "Salvar WAV"
                enabled: panel.outputId !== "" && panel.controller && !panel.working
                onClicked: {
                    narrationSaveDialog.resultProjectId = panel.controller.projectId;
                    narrationSaveDialog.resultAssetId = panel.outputId;
                    narrationSaveDialog.open();
                }
            }
            PvsButton {
                objectName: "voiceAddToTimeline"
                text: "Adicionar à timeline"
                enabled: panel.outputId !== "" && panel.timeline && !panel.working
                         && panel.controller.resultKind !== "voice-conversion"
                onClicked: panel.timeline.addClipFromAsset("voice", panel.outputId, panel.timeline.playhead)
            }
        }
    }
}
