import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Inspector (FASE 18): clipe selecionado — propriedades + audio.
// Volume/speed/mute via timelineController; audio via audioController
// (variantes nao-destrutivas + troca de fonte preservando posicao).
//
// Visual: `PvsPanel` (mesmo chrome do `.panel` do web) com rolagem, porque o
// conteudo passa da altura fixa que o Main.qml reserva (320 px).
Item {
    id: insp
    required property var timeline
    required property var audio
    required property var media
    required property var grade
    required property string projectId
    signal compositionSlipRequested(string clipId, string viewId, string contextToken)
    signal compositionTrimRequested(string clipId, string viewId, string contextToken)
    signal compositionRateRequested(string clipId, string viewId, string contextToken)
    signal compositionRollRequested(string clipId, string viewId, string contextToken)
    signal compositionSlideRequested(string clipId, string viewId, string contextToken)
    signal compositionOwnerTemporalRequested(string groupId, string operation)

    property var clip: null
    // Embutido num painel maior (aba "Ferramentas"): nao desenha chrome
    // proprio nem repete o titulo, que ja esta no painel de fora.
    property bool embutido: false

    // ---- pilha de efeitos (itens 77/79) -----------------------------
    // Faixas e nomes batem com `EFFECT_RANGES` do nucleo: se divergirem, o
    // slider deixa o usuario mandar um valor que o core vai descartar.
    property int limiteEfeitos: 12
    readonly property var faixasEfeito: {
        "Brilho": [-1.0, 1.0, "brightness"],
        "Contraste": [0.0, 2.0, "contrast"],
        "Saturação": [0.0, 3.0, "saturation"],
        "Desfoque": [0.0, 8.0, "blur"],
        "Temperatura": [-1.0, 1.0, "temperature"],
        "Vinheta": [0.0, 1.0, "vignette"]
    }
    // Valor inicial de cada efeito: NEUTRO o efeito nao muda o pixel e o
    // nucleo o descarta, entao comeca-se num ponto que ja se ve.
    readonly property var iniciaisEfeito: {
        "Brilho": 0.15, "Contraste": 1.2, "Saturação": 1.2,
        "Desfoque": 1.0, "Temperatura": 0.15, "Vinheta": 0.35
    }
    property var tiposDeEfeito: {
        var labels = ["", "Brilho", "Contraste", "Saturação", "Desfoque", "Temperatura", "Vinheta"];
        var legacy = ["brightness", "contrast", "saturation", "blur", "temperature", "vignette"];
        var catalog = insp.timeline ? insp.timeline.effectCatalog : [];
        for (var i=0;i<catalog.length;i++)
            if (legacy.indexOf(catalog[i].id) < 0) labels.push(catalog[i].label);
        return labels;
    }
    property var pilha: (insp.timeline && insp.clip)
        ? insp.timeline.effectStack(insp.timeline.selectedClipId) : []
    // Itens 78/80: pilhas do mestre (asset) e da trilha do clipe atual.
    property var pilhaMestre: (insp.timeline && insp.clip && insp.clip.assetId)
        ? insp.timeline.stackFor("master", insp.clip.assetId) : []
    property var pilhaTrilha: (insp.timeline && insp.clip && insp.clip.trackId)
        ? insp.timeline.stackFor("track", insp.clip.trackId) : []
    property var composicao: ({})
    property var trechosComposicao: ({})

    function parametrosComposicao(tipo) {
        var catalogo = insp.timeline ? insp.timeline.effectCatalog : [];
        for (var i = 0; i < catalogo.length; i++) {
            if (catalogo[i].id === tipo)
                return catalogo[i].params || [];
        }
        return [];
    }

    function nomeEfeito(chave) {
        for (var nome in insp.faixasEfeito) {
            if (insp.faixasEfeito[nome][2] === chave)
                return nome;
        }
        var catalogo = insp.timeline ? insp.timeline.effectCatalog : [];
        for (var i = 0; i < catalogo.length; i++)
            if (catalogo[i].id === chave) return catalogo[i].label;
        return chave;
    }
    function minEfeito(chave) {
        var f = insp.faixasEfeito[insp.nomeEfeito(chave)];
        return f ? f[0] : 0.0;
    }
    function maxEfeito(chave) {
        var f = insp.faixasEfeito[insp.nomeEfeito(chave)];
        return f ? f[1] : 1.0;
    }
    function chaveEfeito(rotulo) {
        var f = insp.faixasEfeito[rotulo];
        if (f) return f[2];
        var catalog = insp.timeline ? insp.timeline.effectCatalog : [];
        for (var i=0;i<catalog.length;i++)
            if (catalog[i].label === rotulo) return catalog[i].id;
        return "";
    }
    function neutroEfeito(rotulo) {
        return insp.iniciaisEfeito[rotulo] !== undefined
            ? insp.iniciaisEfeito[rotulo] : 0.1;
    }

    // Titulo secundario do painel: diz de que clipe se esta falando.
    // `clip.duration` e a duracao da FONTE; o que ocupa a timeline e
    // `duration / speed` (mesma conta do core).
    function subtitulo() {
        if (!insp.clip)
            return "Nada selecionado";
        var inicio = insp.clip.timelineStart || 0;
        var saida = (insp.clip.duration || 0) / (insp.clip.speed || 1);
        return (insp.clip.track || "") + " · " + fmtT(inicio) + " – " + fmtT(inicio + saida);
    }

    function refreshClip() {
        var found = null;
        if (!insp.timeline) {
            insp.clip = null;
            insp.composicao = ({});
            insp.trechosComposicao = ({});
            return;
        }
        var tracks = insp.timeline.tracks || [];
        for (var t = 0; t < tracks.length && !found; t++) {
            var clips = tracks[t].clips || [];
            for (var c = 0; c < clips.length; c++) {
                if (clips[c].clipId === insp.timeline.selectedClipId) {
                    found = clips[c];
                    break;
                }
            }
        }
        insp.clip = found;
        var ownerId = insp.timeline.selectedCompositionId || "";
        insp.composicao = ownerId ? insp.timeline.selectedComposition
            : found ? insp.timeline.compositionGroup(found.clipId) : ({});
        insp.trechosComposicao = ownerId ? insp.timeline.compositionOwnerViews(ownerId)
            : found && (found.compositionGroupIds || []).length
                ? insp.timeline.compositionMemberViews(found.clipId) : ({});
    }

    Connections {
        target: insp.timeline
        function onSelectionChanged() { insp.refreshClip(); }
        function onTimelineChanged() { insp.refreshClip(); }
    }
    Component.onCompleted: insp.refreshClip()

    Connections {
        target: insp.audio
        function onProcessFinished(ok) {
            if (ok && insp.media) insp.media.refresh();
            if (ok && insp.timeline) insp.timeline.refresh();
        }
    }

    function selectedAudioStream() {
        return insp.clip && insp.clip.audioStream !== undefined ? insp.clip.audioStream : 0;
    }

    // ---- transicao (item 87) ------------------------------------------
    function transicaoDoClip() {
        if (!insp.timeline || !insp.clip)
            return ({});
        return insp.timeline.clipTransition(insp.timeline.selectedClipId) || ({});
    }
    function resumoTransicao() {
        var t = insp.transicaoDoClip();
        if (!t || !t.type)
            return "nenhuma";
        var state = insp.timeline.clipTransitionStatus(insp.timeline.selectedClipId);
        return t.type + " · " + Number(state.effectiveDuration || 0).toFixed(2) + "s"
                + (Math.abs(Number(t.duration || 0) - Number(state.effectiveDuration || 0)) > 0.000001
                   ? " (salva: " + Number(t.duration || 0).toFixed(2) + "s)" : "");
    }
    function indiceTipoTrans() {
        var t = insp.transicaoDoClip();
        var cat = insp.timeline ? (insp.timeline.transitionCatalog || []) : [];
        for (var i = 0; i < cat.length; i++) {
            if (cat[i].id === t.type)
                return i;
        }
        return -1;
    }
    function indiceTexto(lista, valor, padrao) {
        var i = lista.indexOf(valor);
        return i < 0 ? Math.max(0, lista.indexOf(padrao)) : i;
    }
    function aplicarTransicao() {
        if (!insp.timeline || !insp.clip)
            return;
        insp.timeline.setClipTransition(
            insp.timeline.selectedClipId,
            comboTipoTrans.currentValue !== undefined && comboTipoTrans.currentValue !== ""
                ? comboTipoTrans.currentValue : comboTipoTrans.currentText,
            sliderDurTrans.value,
            campoDirecaoTrans.text,
            comboAlinTrans.currentText,
            comboEasingTrans.currentText);
    }
    function salvarTransicaoPadrao() {
        if (!insp.timeline)
            return;
        insp.timeline.setDefaultTransition(
            comboTipoTrans.currentValue !== undefined && comboTipoTrans.currentValue !== ""
                ? comboTipoTrans.currentValue : comboTipoTrans.currentText,
            sliderDurTrans.value,
            campoDirecaoTrans.text,
            comboAlinTrans.currentText,
            comboEasingTrans.currentText);
    }

    // ---- blocos reutilizados ------------------------------------------
    component Titulo: Label {
        color: Theme.text
        font.pixelSize: Theme.fontMd
        font.bold: true
    }
    component Dica: Label {
        color: Theme.muted
        font.pixelSize: Theme.fontXs
        wrapMode: Text.Wrap
    }
    component Separador: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: Theme.lineSoft
    }
    // Rotulo + valor alinhados nas pontas, como `.field-label` do web.
    component LinhaRotulo: RowLayout {
        property alias rotulo: texto.text
        property alias valor: numero.text
        Layout.fillWidth: true
        spacing: 8
        Label {
            id: texto
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Item { Layout.fillWidth: true }
        Label {
            id: numero
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
    }

    PvsPanel {
        anchors.fill: parent
        flat: insp.embutido
        title: insp.embutido ? "" : "Inspector"
        subtitle: insp.embutido ? "" : insp.subtitulo()

        ScrollView {
            id: rolagem
            objectName: "inspectorScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            ColumnLayout {
                width: rolagem.availableWidth
                spacing: 10

                // ---- vazio -------------------------------------------
                Label {
                    visible: insp.clip === null && !insp.composicao.groupId
                    text: "Selecione um clipe na timeline para ajustar volume, " +
                          "velocidade e sobreposição. A cor abaixo vale para o " +
                          "projeto inteiro."
                    color: Theme.muted
                    font.pixelSize: Theme.fontSm
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }

                ColumnLayout {
                    id: composicaoHerdada
                    objectName: "inheritedCompositionPanel"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: Math.max(0, rolagem.availableWidth - 16)
                    visible: !!insp.composicao.groupId
                    LinhaRotulo {
                        rotulo: "Composição herdada"
                        valor: insp.composicao.name || ""
                    }
                    Dica {
                        text: "Estes efeitos e o volume são aplicados ao conjunto. Os clipes continuam editáveis."
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    Dica {
                        Layout.fillWidth: true
                        visible: insp.composicao.memberCount === 0
                        text: "Canvas sem membros. A prévia e a exportação preservam a duração da composição."
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.gap
                        Button { objectName: "compositionCopy"; text: "Copiar conjunto"; onClicked: { insp.timeline.selectComposition(insp.composicao.groupId, false); insp.timeline.copySelected(); } }
                        Button { objectName: "compositionDuplicate"; text: "Duplicar conjunto"; onClicked: { insp.timeline.selectComposition(insp.composicao.groupId, false); insp.timeline.duplicateSelected(); } }
                        Button { objectName: "compositionDelete"; text: "Excluir conjunto"; enabled: !insp.composicao.locked; onClicked: { insp.timeline.selectComposition(insp.composicao.groupId, false); insp.timeline.deleteSelected(); } }
                        Button { objectName: "compositionOwnerEdge"; text: "Bordas do conjunto"; enabled: !insp.composicao.locked; onClicked: insp.compositionOwnerTemporalRequested(insp.composicao.groupId, "extend") }
                        Button { objectName: "compositionOwnerDuration"; text: insp.composicao.freeze ? "Duração da espera" : "Duração e velocidade"; enabled: !insp.composicao.locked; onClicked: insp.compositionOwnerTemporalRequested(insp.composicao.groupId, insp.composicao.freeze ? "hold_duration" : "rate_stretch") }
                    }
                    Label { text: "Faixa da composição"; color: Theme.muted }
                    ComboBox {
                        id: compositionLane
                        objectName: "compositionOwnerTrack"
                        Layout.fillWidth: true
                        model: (insp.composicao.destinationTracks || insp.timeline.tracks || []).filter(function(t) { return t.kind === "video"; })
                        textRole: "name"
                        valueRole: "trackId"
                        enabled: !insp.composicao.locked
                        currentIndex: {
                            for (var i = 0; i < model.length; ++i)
                                if (model[i].trackId === insp.composicao.trackId) return i;
                            return -1;
                        }
                        onActivated: insp.timeline.setCompositionGroupTrack(insp.composicao.groupId, String(currentValue))
                    }
                    CheckBox {
                        id: mostrarTrechosComposicao
                        objectName: "compositionViewsToggle"
                        text: "Ver trechos da composição"
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        visible: mostrarTrechosComposicao.checked
                        Dica {
                            Layout.fillWidth: true
                            text: insp.trechosComposicao.ok === false
                                ? (insp.trechosComposicao.error || "Atualize a composição.")
                                : "Selecione um trecho para posicionar o cursor. Trechos diferentes podem usar o mesmo clipe."
                        }
                        Repeater {
                            model: insp.trechosComposicao.views || []
                            delegate: ColumnLayout {
                                id: trechoComposicao
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Button {
                                    objectName: "compositionView_" + trechoComposicao.modelData.viewId
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    text: trechoComposicao.modelData.label + " · " + insp.fmtT(trechoComposicao.modelData.timelineStart)
                                        + " – " + insp.fmtT(trechoComposicao.modelData.timelineEnd)
                                        + (trechoComposicao.modelData.frozenContributor ? " · congelado"
                                           : trechoComposicao.modelData.heldContributor ? " · espera" : "")
                                    contentItem: Label {
                                        text: parent.text
                                        color: Theme.text
                                        elide: Text.ElideRight
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                    onClicked: insp.timeline.revealCompositionView(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.trechosComposicao.contextToken)
                                }
                                Flow {
                                  Layout.fillWidth: true
                                  Layout.minimumWidth: 0
                                  spacing: Theme.gap
                                  Button {
                                    objectName: "compositionSplit_" + trechoComposicao.modelData.viewId
                                    text: "Dividir"
                                    enabled: trechoComposicao.modelData.temporalInverseAvailable
                                        && insp.timeline.playhead > trechoComposicao.modelData.timelineStart + 0.000001
                                        && insp.timeline.playhead < trechoComposicao.modelData.timelineEnd - 0.000001
                                    onClicked: insp.timeline.splitCompositionView(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.timeline.playhead,
                                        insp.trechosComposicao.contextToken)
                                }
                                Button {
                                    objectName: "compositionTrim_" + trechoComposicao.modelData.viewId
                                    text: "Aparar borda"
                                    enabled: trechoComposicao.modelData.temporalInverseAvailable
                                    onClicked: insp.compositionTrimRequested(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.trechosComposicao.contextToken)
                                }
                                Button {
                                    objectName: "compositionSlip_" + trechoComposicao.modelData.viewId
                                    text: "Slip da fonte"
                                    onClicked: insp.compositionSlipRequested(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.trechosComposicao.contextToken)
                                }
                                Button {
                                    objectName: "compositionRate_" + trechoComposicao.modelData.viewId
                                    text: "Duração na fonte"
                                    onClicked: insp.compositionRateRequested(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.trechosComposicao.contextToken)
                                }
                                Button {
                                    objectName: "compositionRoll_" + trechoComposicao.modelData.viewId
                                    text: "Roll na saída"
                                    enabled: trechoComposicao.modelData.temporalInverseAvailable
                                    onClicked: insp.compositionRollRequested(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.trechosComposicao.contextToken)
                                }
                                Button {
                                    objectName: "compositionSlide_" + trechoComposicao.modelData.viewId
                                    text: "Slide do trecho"
                                    enabled: trechoComposicao.modelData.temporalInverseAvailable
                                    onClicked: insp.compositionSlideRequested(trechoComposicao.modelData.clipId,
                                        trechoComposicao.modelData.viewId, insp.trechosComposicao.contextToken)
                                }
                                }
                            }
                        }
                        Repeater {
                            model: insp.trechosComposicao.outsideMembers || []
                            delegate: Button {
                                required property var modelData
                                objectName: "compositionOutside_" + modelData.clipId
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                text: modelData.label + " · fora da janela"
                                contentItem: Label {
                                    text: parent.text
                                    color: Theme.muted
                                    elide: Text.ElideRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                onClicked: insp.timeline.selectClip(modelData.clipId)
                            }
                        }
                    }
                    CheckBox {
                        objectName: "compositionMuted"
                        enabled: !insp.composicao.locked
                        text: "Silenciar composição"
                        checked: !!insp.composicao.muted
                        onClicked: insp.timeline.setCompositionGroupMuted(insp.composicao.groupId, checked)
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: insp.composicao.clockDomain === "source" ? "Início na fonte do pai" : "Início do conjunto"; color: Theme.muted; Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight }
                        SpinBox {
                            id: composicaoInicio
                            objectName: "compositionStart"
                            enabled: !insp.composicao.locked
                            property bool consumesTimelineKeys: true
                            Layout.preferredWidth: 120
                            from: 0; to: 86400000; stepSize: 100
                            editable: true
                            value: Math.round((insp.composicao.clockDomain === "source" ? insp.composicao.sourceTimelineStart : (insp.composicao.timelineStart || 0)) * 1000)
                            validator: DoubleValidator {
                                bottom: 0; top: composicaoInicio.to / 1000; decimals: 3
                                notation: DoubleValidator.StandardNotation
                                locale: composicaoInicio.locale.name
                            }
                            textFromValue: function(value, locale) { return (value / 1000).toLocaleString(locale, "f", 3); }
                            valueFromText: function(text, locale) { return Math.round(Number.fromLocaleString(locale, text) * 1000); }
                            onValueModified: insp.timeline.moveCompositionGroup(insp.composicao.groupId, value / 1000)
                        }
                        Label { text: "s"; color: Theme.muted }
                    }
                    Label { text: "Volume do conjunto"; color: Theme.muted }
                    PvsSlider {
                        objectName: "compositionVolume"
                        enabled: !insp.composicao.locked
                        property bool consumesTimelineKeys: true
                        Layout.fillWidth: true
                        from: 0; to: 4; stepSize: 0.01
                        value: insp.composicao.volume === undefined ? 1 : insp.composicao.volume
                        onMoved: insp.timeline.setCompositionGroupVolume(insp.composicao.groupId, value)
                    }
                    Repeater {
                        model: insp.composicao.effects || []
                        delegate: ColumnLayout {
                            id: efeitoComposicao
                            enabled: !insp.composicao.locked
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            Layout.maximumWidth: composicaoHerdada.width
                            RowLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                Layout.maximumWidth: efeitoComposicao.width
                                CheckBox {
                                    objectName: "compositionEffectEnabled_" + efeitoComposicao.modelData.id
                                    text: insp.nomeEfeito(efeitoComposicao.modelData.type)
                                    checked: efeitoComposicao.modelData.enabled !== false
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    onClicked: insp.timeline.setStackEffectEnabled("composition",
                                        insp.composicao.groupId, efeitoComposicao.modelData.id, checked)
                                }
                                Button {
                                    text: "▲"
                                    Layout.preferredWidth: 28
                                    Layout.minimumWidth: 28
                                    onClicked: insp.timeline.moveStackEffect("composition",
                                        insp.composicao.groupId, efeitoComposicao.modelData.id, -1)
                                }
                                Button {
                                    text: "▼"
                                    Layout.preferredWidth: 28
                                    Layout.minimumWidth: 28
                                    onClicked: insp.timeline.moveStackEffect("composition",
                                        insp.composicao.groupId, efeitoComposicao.modelData.id, 1)
                                }
                                Button {
                                    objectName: "compositionEffectRemove_" + efeitoComposicao.modelData.id
                                    text: "✕"
                                    Layout.preferredWidth: 28
                                    Layout.minimumWidth: 28
                                    onClicked: insp.timeline.removeStackEffect("composition",
                                        insp.composicao.groupId, efeitoComposicao.modelData.id)
                                }
                            }
                            PvsSlider {
                                objectName: "compositionEffectValue_" + efeitoComposicao.modelData.id
                                property bool consumesTimelineKeys: true
                                Layout.fillWidth: true
                                visible: efeitoComposicao.modelData.value !== undefined
                                enabled: efeitoComposicao.modelData.enabled !== false
                                from: insp.minEfeito(efeitoComposicao.modelData.type)
                                to: insp.maxEfeito(efeitoComposicao.modelData.type)
                                stepSize: 0.01
                                value: efeitoComposicao.modelData.value === undefined ? 0 : efeitoComposicao.modelData.value
                                onMoved: insp.timeline.setStackEffectValue("composition",
                                    insp.composicao.groupId, efeitoComposicao.modelData.id, value)
                            }
                            Repeater {
                                model: insp.parametrosComposicao(efeitoComposicao.modelData.type)
                                delegate: RowLayout {
                                    id: parametroComposicao
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Label { text: parametroComposicao.modelData.label; color: Theme.muted }
                                    PvsSlider {
                                        property bool consumesTimelineKeys: true
                                        Layout.fillWidth: true
                                        from: parametroComposicao.modelData.min
                                        to: parametroComposicao.modelData.max
                                        stepSize: 0.01
                                        value: (efeitoComposicao.modelData.params || {})[parametroComposicao.modelData.key]
                                            === undefined ? parametroComposicao.modelData.default
                                            : efeitoComposicao.modelData.params[parametroComposicao.modelData.key]
                                        onMoved: insp.timeline.setStackEffectParam("composition", insp.composicao.groupId,
                                            efeitoComposicao.modelData.id, parametroComposicao.modelData.key, value)
                                    }
                                }
                            }
                        }
                    }
                    ComboBox {
                        objectName: "compositionNewEffect"
                        enabled: !insp.composicao.locked
                        Layout.fillWidth: true
                        model: insp.tiposDeEfeito
                        displayText: currentIndex <= 0 ? "Adicionar efeito ao conjunto…" : currentText
                        onActivated: {
                            if (currentIndex <= 0)
                                return;
                            insp.timeline.addStackEffect("composition", insp.composicao.groupId,
                                insp.chaveEfeito(currentText), insp.neutroEfeito(currentText));
                            currentIndex = 0;
                        }
                    }
                }

                // ---- clipe selecionado -------------------------------
                ColumnLayout {
                    visible: insp.clip !== null
                    Layout.fillWidth: true
                    spacing: 10

                    // Contexto do clipe. O painel de fora (aba Ferramentas)
                    // nao repete isto, entao fica aqui.
                    Label {
                        visible: insp.clip !== null
                        text: insp.subtitulo()
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }

                    WarpPanel {
                        Layout.fillWidth: true
                        timeline: insp.timeline
                        visible: insp.clip !== null && (insp.clip.track === "video" || insp.clip.track === "overlay")
                    }
                    MotionPanel {
                        Layout.fillWidth: true
                        timeline: insp.timeline
                        visible: insp.clip !== null && insp.clip.track === "video"
                    }
                    AutoReframePanel {
                        Layout.fillWidth: true
                        timeline: insp.timeline
                        visible: insp.clip !== null && insp.clip.track === "video"
                    }

                    // ---- texto e legenda ------------------------------
                    ColumnLayout {
                        visible: insp.clip !== null && (insp.clip.track === "text" || insp.clip.track === "caption")
                        Layout.fillWidth: true
                        spacing: 6
                        Label { text: "Texto do clipe"; color: Theme.muted; font.pixelSize: Theme.fontSm }
                        ScrollView {
                            id: clipTextScroll
                            objectName: "clipTextScroll"
                            Layout.fillWidth: true
                            Layout.preferredHeight: 112
                            clip: true
                            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                            TextArea {
                                id: clipTextEditor
                                objectName: "clipTextEditor"
                                property string selectedId: insp.clip ? insp.clip.clipId : ""
                                property string savedText: insp.clip ? (insp.clip.text || "") : ""
                                onSelectedIdChanged: text = savedText
                                onSavedTextChanged: text = savedText
                                text: savedText
                                width: clipTextScroll.availableWidth
                                readOnly: insp.clip ? !!insp.clip.locked : true
                                wrapMode: TextEdit.Wrap
                                selectByMouse: true
                                color: Theme.text
                                padding: 8
                                background: Rectangle { color: Theme.stage; border.color: Theme.line; radius: 6 }
                            }
                        }
                        PvsButton {
                            objectName: "applyClipText"
                            text: "Aplicar texto"
                            small: true
                            enabled: insp.clip !== null && !insp.clip.locked
                                     && clipTextEditor.text.trim().length > 0
                                     && clipTextEditor.text.trim().length <= 2000
                                     && clipTextEditor.text.trim() !== clipTextEditor.savedText
                            onClicked: insp.timeline.setClipText(insp.clip.clipId, clipTextEditor.text)
                        }
                    }

                    // ---- alinhar / distribuir (item 31) ---------------
                    // Align a single visual clip to its frame, or a selection.
                    // Animated poses translate the whole curve at the playhead.
                    ColumnLayout {
                        visible: insp.timeline
                                 && insp.timeline.selectionCount >= 1
                                 && insp.clip !== null && (insp.clip.track === "video" || insp.clip.track === "overlay")
                        Layout.fillWidth: true
                        spacing: 6

                        Label {
                            text: "Alinhar no playhead (" + insp.timeline.selectionCount + ")"
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            columns: width >= 360 ? 6 : 3
                            columnSpacing: 4
                            rowSpacing: 4
                            Repeater {
                                model: [
                                    ["left", "Esq"], ["center", "Centro"],
                                    ["right", "Dir"], ["top", "Topo"],
                                    ["middle", "Meio"], ["bottom", "Base"]
                                ]
                                delegate: PvsButton {
                                    required property var modelData
                                    readonly property var opcao: modelData
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    variant: "secondary"
                                    text: opcao[1]
                                    objectName: "alinhar_" + opcao[0]
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Move a animação inteira sem mudar seus tempos. Fora do trecho usa a borda mais próxima."
                                    onClicked: insp.timeline.alignSelection(
                                        (opcao[0] === "top" || opcao[0] === "middle"
                                         || opcao[0] === "bottom") ? "vertical" : "horizontal",
                                        opcao[0])
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            PvsButton {
                                Layout.fillWidth: true
                                variant: "secondary"
                                text: "Distribuir H"
                                objectName: "alinhar_distribuir_h"
                                enabled: insp.timeline.selectionCount >= 3
                                onClicked: insp.timeline.alignSelection(
                                    "horizontal", "distribute")
                            }
                            PvsButton {
                                Layout.fillWidth: true
                                variant: "secondary"
                                text: "Distribuir V"
                                objectName: "alinhar_distribuir_v"
                                enabled: insp.timeline.selectionCount >= 3
                                onClicked: insp.timeline.alignSelection(
                                    "vertical", "distribute")
                            }
                        }
                    }

                    // ---- transicao (item 87) --------------------------
                    // Duracao, alinhamento, direcao e easing da transicao de
                    // ENTRADA do clipe; o mesmo controle do Premiere.
                    ColumnLayout {
                        visible: insp.clip !== null
                                 && (insp.clip.track === "video"
                                     || insp.clip.track === "overlay")
                        Layout.fillWidth: true
                        spacing: 6

                        LinhaRotulo {
                            rotulo: "Transição"
                            valor: insp.resumoTransicao()
                        }
                        Label {
                            objectName: "transitionAvailabilityNotice"
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            color: Theme.muted
                            text: {
                                var clip = insp.clip;
                                var revision = insp.timeline ? insp.timeline.revision : 0;
                                return clip && insp.timeline ? insp.timeline.clipTransitionStatus(clip.clipId).reason || "" : "";
                            }
                            visible: text.length > 0
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            ComboBox {
                                id: comboTipoTrans
                                Layout.fillWidth: true
                                objectName: "transicaoTipo"
                                model: insp.timeline ? insp.timeline.transitionCatalog : []
                                textRole: "label"
                                valueRole: "id"
                                currentIndex: insp.indiceTipoTrans()
                                onActivated: insp.aplicarTransicao()
                            }
                            ComboBox {
                                id: comboAlinTrans
                                objectName: "transicaoAlinhamento"
                                Layout.preferredWidth: 92
                                model: ["start", "center", "end"]
                                currentIndex: insp.indiceTexto(
                                    model, insp.transicaoDoClip().alignment, "end")
                                onActivated: insp.aplicarTransicao()
                            }
                            ComboBox {
                                id: comboEasingTrans
                                objectName: "transicaoEasing"
                                Layout.preferredWidth: 110
                                model: ["linear", "ease_in", "ease_out",
                                        "ease_in_out", "ease_out_in", "hold"]
                                currentIndex: insp.indiceTexto(
                                    model, insp.transicaoDoClip().easing, "linear")
                                onActivated: insp.aplicarTransicao()
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Label {
                                text: "Duração"
                                color: Theme.muted
                                font.pixelSize: Theme.fontXs
                            }
                            PvsSlider {
                                id: sliderDurTrans
                                objectName: "transicaoDuracao"
                                Layout.fillWidth: true
                                from: 0.1
                                to: 5.0
                                stepSize: 0.05
                                value: Number(insp.transicaoDoClip().duration || 0.6)
                                onMoved: insp.aplicarTransicao()
                            }
                            Label {
                                text: Number(sliderDurTrans.value).toFixed(2) + "s"
                                color: Theme.muted
                                font.pixelSize: Theme.fontXs
                                Layout.preferredWidth: 40
                            }
                            TextField {
                                id: campoDirecaoTrans
                                objectName: "transicaoDirecao"
                                Layout.preferredWidth: 84
                                placeholderText: "direção"
                                text: insp.transicaoDoClip().direction || ""
                                onEditingFinished: insp.aplicarTransicao()
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            PvsButton {
                                id: btAplicarTrans
                                text: "Aplicar"
                                small: true
                                variant: "primary"
                                onClicked: insp.aplicarTransicao()
                            }
                            PvsButton {
                                id: btRemoverTrans
                                text: "Remover"
                                small: true
                                variant: "ghost"
                                enabled: insp.transicaoDoClip().type !== undefined
                                onClicked: insp.timeline.clearClipTransition(
                                    insp.timeline.selectedClipId)
                            }
                            PvsButton {
                                id: btPadraoTrans
                                text: "Salvar padrão"
                                small: true
                                variant: "secondary"
                                onClicked: insp.salvarTransicaoPadrao()
                            }
                        }
                    }


                    // ---- pilha de efeitos (itens 77/79) ---------------
                    // A ordem da lista e a ordem de aplicacao; desligar nao
                    // remove (o valor volta quando religar).
                    LinhaRotulo {
                        rotulo: "Efeitos"
                        valor: insp.pilha.length + "/" + insp.limiteEfeitos
                    }
                    Repeater {
                        model: insp.pilha
                        delegate: Column {
                            id: linha
                            required property var modelData
                            // `efeito` qualificado: acesso direto a `modelData`
                            // dentro do delegate gera aviso de acesso nao
                            // qualificado no qmllint e acopla o corpo ao modelo.
                            readonly property var efeito: modelData
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                width: parent.width
                                spacing: 6
                                Rectangle {
                                    objectName: "efeitoLiga_" + linha.efeito.id
                                    Layout.preferredWidth: 14
                                    Layout.preferredHeight: 14
                                    radius: 3
                                    color: linha.efeito.enabled === false
                                        ? Theme.surface2 : Theme.accent
                                    border.width: 1
                                    border.color: linha.efeito.enabled === false
                                        ? Theme.lineSoft : Theme.accent
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.setEffectEnabled(
                                            insp.timeline.selectedClipId,
                                            linha.efeito.id,
                                            linha.efeito.enabled === false)
                                    }
                                }
                                Label {
                                    text: insp.nomeEfeito(linha.efeito.type)
                                    color: linha.efeito.enabled === false
                                        ? Theme.muted : Theme.text
                                    font.pixelSize: Theme.fontXs
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                                // Sobe / desce: a ordem muda o resultado.
                                Label {
                                    objectName: "efeitoSobe_" + linha.efeito.id
                                    text: "▲"
                                    font.pixelSize: 9
                                    color: Theme.muted
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.moveEffect(
                                            insp.timeline.selectedClipId,
                                            linha.efeito.id, -1)
                                    }
                                }
                                Label {
                                    objectName: "efeitoDesce_" + linha.efeito.id
                                    text: "▼"
                                    font.pixelSize: 9
                                    color: Theme.muted
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.moveEffect(
                                            insp.timeline.selectedClipId,
                                            linha.efeito.id, 1)
                                    }
                                }
                                Label {
                                    objectName: "efeitoRemove_" + linha.efeito.id
                                    text: "✕"
                                    font.pixelSize: 10
                                    color: Theme.red
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.removeEffect(
                                            insp.timeline.selectedClipId,
                                            linha.efeito.id)
                                    }
                                }
                            }
                            EditGestureSlider {
                                objectName: "efeitoValor_" + linha.efeito.id
                                gestureController: insp.timeline
                                gestureKey: "effect:" + insp.timeline.selectedClipId + ":" + linha.efeito.id
                                Layout.fillWidth: true
                                from: insp.minEfeito(linha.efeito.type)
                                to: insp.maxEfeito(linha.efeito.type)
                                stepSize: 0.01
                                visible: linha.efeito.value !== undefined
                                value: linha.efeito.value === undefined ? 0 : linha.efeito.value
                                enabled: linha.efeito.enabled !== false
                                onMoved: insp.timeline.setEffectValue(
                                    insp.timeline.selectedClipId,
                                    linha.efeito.id, value)
                            }
                            EffectParameters {
                                timeline: insp.timeline
                                effect: linha.efeito
                                scope: "clip"
                                reference: insp.timeline.selectedClipId
                            }
                        }
                    }
                    // Adicionar: sem isto o usuario nao tem como por o
                    // primeiro efeito na pilha.
                    ComboBox {
                        objectName: "efeitoNovo"
                        Layout.fillWidth: true
                        visible: insp.clip !== null && insp.pilha.length < insp.limiteEfeitos
                        model: insp.tiposDeEfeito
                        displayText: currentIndex <= 0
                            ? "Adicionar efeito…" : currentText
                        onActivated: {
                            if (currentIndex <= 0)
                                return;
                            insp.timeline.addEffect(
                                insp.timeline.selectedClipId,
                                insp.chaveEfeito(currentText),
                                insp.neutroEfeito(currentText));
                            currentIndex = 0;
                        }
                    }

                    // ---- efeitos do MESTRE (item 78) ------------------
                    // A pilha do asset: vale para TODAS as instancias do
                    // arquivo na timeline. Mesma cara da pilha do clipe,
                    // com nomes proprios para os testes acharem cada uma.
                    LinhaRotulo {
                        rotulo: "Efeitos do mestre"
                        valor: insp.pilhaMestre.length + "/" + insp.limiteEfeitos
                        visible: insp.clip !== null && insp.clip.assetId !== ""
                    }
                    Dica {
                        text: "Vale para todas as instâncias deste arquivo."
                        visible: insp.clip !== null && insp.clip.assetId !== ""
                    }
                    Repeater {
                        model: insp.pilhaMestre
                        delegate: Column {
                            id: linhaMestre
                            required property var modelData
                            readonly property var efeito: modelData
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                width: parent.width
                                spacing: 6
                                Rectangle {
                                    objectName: "mestreLiga_" + linhaMestre.efeito.id
                                    Layout.preferredWidth: 14
                                    Layout.preferredHeight: 14
                                    radius: 3
                                    color: linhaMestre.efeito.enabled === false
                                        ? Theme.surface2 : Theme.accent
                                    border.width: 1
                                    border.color: linhaMestre.efeito.enabled === false
                                        ? Theme.lineSoft : Theme.accent
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.setStackEffectEnabled(
                                            "master", insp.clip.assetId,
                                            linhaMestre.efeito.id,
                                            linhaMestre.efeito.enabled === false)
                                    }
                                }
                                Label {
                                    text: insp.nomeEfeito(linhaMestre.efeito.type)
                                    color: linhaMestre.efeito.enabled === false
                                        ? Theme.muted : Theme.text
                                    font.pixelSize: Theme.fontXs
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                                Label {
                                    objectName: "mestreSobe_" + linhaMestre.efeito.id
                                    text: "▲"
                                    font.pixelSize: 9
                                    color: Theme.muted
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.moveStackEffect(
                                            "master", insp.clip.assetId,
                                            linhaMestre.efeito.id, -1)
                                    }
                                }
                                Label {
                                    objectName: "mestreDesce_" + linhaMestre.efeito.id
                                    text: "▼"
                                    font.pixelSize: 9
                                    color: Theme.muted
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.moveStackEffect(
                                            "master", insp.clip.assetId,
                                            linhaMestre.efeito.id, 1)
                                    }
                                }
                                Label {
                                    objectName: "mestreRemove_" + linhaMestre.efeito.id
                                    text: "✕"
                                    font.pixelSize: 10
                                    color: Theme.red
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.removeStackEffect(
                                            "master", insp.clip.assetId,
                                            linhaMestre.efeito.id)
                                    }
                                }
                            }
                            PvsSlider {
                                objectName: "mestreValor_" + linhaMestre.efeito.id
                                Layout.fillWidth: true
                                from: insp.minEfeito(linhaMestre.efeito.type)
                                to: insp.maxEfeito(linhaMestre.efeito.type)
                                stepSize: 0.01
                                visible: linhaMestre.efeito.value !== undefined
                                value: linhaMestre.efeito.value === undefined ? 0 : linhaMestre.efeito.value
                                enabled: linhaMestre.efeito.enabled !== false
                                onMoved: insp.timeline.setStackEffectValue(
                                    "master", insp.clip.assetId,
                                    linhaMestre.efeito.id, value)
                            }
                            EffectParameters {
                                timeline: insp.timeline
                                effect: linhaMestre.efeito
                                scope: "master"
                                reference: insp.clip ? insp.clip.assetId : ""
                            }
                        }
                    }
                    ComboBox {
                        objectName: "mestreNovo"
                        Layout.fillWidth: true
                        visible: insp.clip !== null && insp.clip.assetId !== ""
                                 && insp.pilhaMestre.length < insp.limiteEfeitos
                        model: insp.tiposDeEfeito
                        displayText: currentIndex <= 0
                            ? "Adicionar efeito ao mestre…" : currentText
                        onActivated: {
                            if (currentIndex <= 0)
                                return;
                            insp.timeline.addStackEffect(
                                "master", insp.clip.assetId,
                                insp.chaveEfeito(currentText),
                                insp.neutroEfeito(currentText));
                            currentIndex = 0;
                        }
                    }

                    // ---- efeitos da TRILHA (item 80) ------------------
                    // A pilha da faixa: fecha a cadeia de todos os clipes
                    // dela (look global da trilha).
                    LinhaRotulo {
                        rotulo: "Efeitos da trilha"
                        valor: insp.pilhaTrilha.length + "/" + insp.limiteEfeitos
                        visible: insp.clip !== null
                    }
                    Dica {
                        text: "Fecha a cadeia de todos os clipes desta trilha."
                        visible: insp.clip !== null
                    }
                    Repeater {
                        model: insp.pilhaTrilha
                        delegate: Column {
                            id: linhaTrilha
                            required property var modelData
                            readonly property var efeito: modelData
                            Layout.fillWidth: true
                            spacing: 4

                            RowLayout {
                                width: parent.width
                                spacing: 6
                                Rectangle {
                                    objectName: "trilhaLiga_" + linhaTrilha.efeito.id
                                    Layout.preferredWidth: 14
                                    Layout.preferredHeight: 14
                                    radius: 3
                                    color: linhaTrilha.efeito.enabled === false
                                        ? Theme.surface2 : Theme.accent
                                    border.width: 1
                                    border.color: linhaTrilha.efeito.enabled === false
                                        ? Theme.lineSoft : Theme.accent
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.setStackEffectEnabled(
                                            "track", insp.clip.trackId,
                                            linhaTrilha.efeito.id,
                                            linhaTrilha.efeito.enabled === false)
                                    }
                                }
                                Label {
                                    text: insp.nomeEfeito(linhaTrilha.efeito.type)
                                    color: linhaTrilha.efeito.enabled === false
                                        ? Theme.muted : Theme.text
                                    font.pixelSize: Theme.fontXs
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                                Label {
                                    objectName: "trilhaSobe_" + linhaTrilha.efeito.id
                                    text: "▲"
                                    font.pixelSize: 9
                                    color: Theme.muted
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.moveStackEffect(
                                            "track", insp.clip.trackId,
                                            linhaTrilha.efeito.id, -1)
                                    }
                                }
                                Label {
                                    objectName: "trilhaDesce_" + linhaTrilha.efeito.id
                                    text: "▼"
                                    font.pixelSize: 9
                                    color: Theme.muted
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.moveStackEffect(
                                            "track", insp.clip.trackId,
                                            linhaTrilha.efeito.id, 1)
                                    }
                                }
                                Label {
                                    objectName: "trilhaRemove_" + linhaTrilha.efeito.id
                                    text: "✕"
                                    font.pixelSize: 10
                                    color: Theme.red
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: insp.timeline.removeStackEffect(
                                            "track", insp.clip.trackId,
                                            linhaTrilha.efeito.id)
                                    }
                                }
                            }
                            PvsSlider {
                                objectName: "trilhaValor_" + linhaTrilha.efeito.id
                                Layout.fillWidth: true
                                from: insp.minEfeito(linhaTrilha.efeito.type)
                                to: insp.maxEfeito(linhaTrilha.efeito.type)
                                stepSize: 0.01
                                visible: linhaTrilha.efeito.value !== undefined
                                value: linhaTrilha.efeito.value === undefined ? 0 : linhaTrilha.efeito.value
                                enabled: linhaTrilha.efeito.enabled !== false
                                onMoved: insp.timeline.setStackEffectValue(
                                    "track", insp.clip.trackId,
                                    linhaTrilha.efeito.id, value)
                            }
                            EffectParameters {
                                timeline: insp.timeline
                                effect: linhaTrilha.efeito
                                scope: "track"
                                reference: insp.clip ? insp.clip.trackId : ""
                            }
                        }
                    }
                    ComboBox {
                        objectName: "trilhaNovo"
                        Layout.fillWidth: true
                        visible: insp.clip !== null
                                 && insp.pilhaTrilha.length < insp.limiteEfeitos
                        model: insp.tiposDeEfeito
                        displayText: currentIndex <= 0
                            ? "Adicionar efeito à trilha…" : currentText
                        onActivated: {
                            if (currentIndex <= 0)
                                return;
                            insp.timeline.addStackEffect(
                                "track", insp.clip.trackId,
                                insp.chaveEfeito(currentText),
                                insp.neutroEfeito(currentText));
                            currentIndex = 0;
                        }
                    }

                    PvsButton {
                        objectName: "loadClipAudioStreamsButton"
                        text: insp.timeline.audioStreamsLoading ? "Lendo faixas…" : "Identificar faixas de áudio"
                        visible: insp.clip !== null && insp.clip.hasAudio && (insp.clip.audioStreams || []).length === 0
                        enabled: !insp.timeline.audioStreamsLoading
                        onClicked: insp.timeline.loadClipAudioStreams(insp.timeline.selectedClipId)
                    }
                    Label {
                        text: "Faixa de áudio do clipe"
                        visible: insp.clip !== null && (insp.clip.audioStreams || []).length > 0
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                    ComboBox {
                        objectName: "clipAudioStreamSelector"
                        Layout.fillWidth: true
                        visible: insp.clip !== null && (insp.clip.audioStreams || []).length > 0
                        enabled: insp.clip !== null && !insp.clip.locked
                        model: insp.clip ? (insp.clip.audioStreams || []).map(function (s) { return s.label; }) : []
                        currentIndex: insp.clip ? Number(insp.clip.audioStream || 0) : 0
                        onActivated: (i) => insp.timeline.setClipAudioStream(insp.timeline.selectedClipId, i)
                    }

                    LinhaRotulo {
                        rotulo: "Volume"
                        valor: Math.round((insp.clip ? insp.clip.volume : 1) * 100) + "%"
                    }
                    PvsSlider {
                        Layout.fillWidth: true
                        from: 0; to: 2; stepSize: 0.05
                        value: insp.clip ? insp.clip.volume : 1.0
                        onMoved: insp.timeline.setClipVolume(insp.timeline.selectedClipId, value)
                    }

                    Label {
                        text: "Velocidade"
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        SpinBox {
                            objectName: "inspectorClipSpeed"
                            Layout.fillWidth: true
                            from: 10; to: 1600; stepSize: 25
                            value: Math.round((insp.clip ? insp.clip.speed : 1) * 100)
                            editable: true
                            textFromValue: function (v) { return (v / 100).toFixed(2) + "x"; }
                            valueFromText: function (t) { return Math.round(parseFloat(t) * 100); }
                            onValueModified: insp.timeline.setClipSpeed(insp.timeline.selectedClipId, value / 100)
                        }
                        PvsButton {
                            small: true
                            variant: insp.clip && insp.clip.muted ? "danger" : "secondary"
                            text: insp.clip && insp.clip.muted ? "Sem som" : "Com som"
                            onClicked: insp.timeline.toggleClipMuted(insp.timeline.selectedClipId)
                        }
                        PvsButton {
                            small: true
                            variant: "secondary"
                            text: insp.clip && insp.clip.locked ? "Destravar" : "Travar"
                            onClicked: insp.timeline.toggleClipLock(insp.timeline.selectedClipId)
                        }
                    }
                    Dica {
                        visible: insp.clip !== null && insp.clip.locked
                        text: "Clipe travado: nao move, nao apara, nao divide nem " +
                              "exclui. Destrave para editar."
                        Layout.fillWidth: true
                    }

                    VisualCompositionPanel {
                        objectName: "visualCompositionPanel"
                        timeline: insp.timeline
                        clip: insp.clip
                    }
                    AudioEffectStack {
                        objectName: "audioEffectStackPanel"
                        timeline: insp.timeline
                        clip: insp.clip
                        visible: insp.clip !== null && insp.timeline.clipHasAudio(insp.timeline.selectedClipId)
                    }

                    // ---- audio ---------------------------------------
                    Separador { visible: insp.hasAudio() }
                    Titulo { text: "Áudio"; visible: insp.hasAudio() }
                    Dica {
                        visible: insp.hasAudio()
                        text: "As variantes são não-destrutivas: o arquivo original " +
                              "fica intacto e a nova versão entra na biblioteca."
                        Layout.fillWidth: true
                    }

                    GridLayout {
                        visible: insp.hasAudio()
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: 8
                        rowSpacing: 8
                        PvsButton {
                            Layout.fillWidth: true
                            text: "Normalizar"
                            onClicked: insp.audio.processAsset(insp.projectId, insp.assetId(), "normalize", insp.selectedAudioStream())
                        }
                        PvsButton {
                            Layout.fillWidth: true
                            text: "Denoise"
                            onClicked: insp.audio.processAsset(insp.projectId, insp.assetId(), "denoise", insp.selectedAudioStream())
                        }
                        PvsButton {
                            Layout.fillWidth: true
                            text: "Compressor"
                            onClicked: insp.audio.processAsset(insp.projectId, insp.assetId(), "compress", insp.selectedAudioStream())
                        }
                        PvsButton {
                            Layout.fillWidth: true
                            text: "Limiter"
                            onClicked: insp.audio.processAsset(insp.projectId, insp.assetId(), "limit", insp.selectedAudioStream())
                        }
                        PvsButton {
                            Layout.fillWidth: true
                            Layout.columnSpan: 2
                            text: "Detectar silêncios"
                            onClicked: insp.audio.analyzeAsset(insp.projectId, insp.assetId(), insp.selectedAudioStream())
                        }
                    }

                    Dica {
                        visible: insp.hasAudio() && insp.silencios().length > 0
                        text: insp.silencios().length + " silêncio(s): " +
                              insp.silencios().map(function (s) {
                                  return fmtT(s.start) + "–" + fmtT(s.end);
                              }).join(", ")
                        Layout.fillWidth: true
                    }

                    PvsButton {
                        visible: insp.hasAudio()
                        Layout.fillWidth: true
                        text: "Usar última variante neste clipe"
                        objectName: "useLatestAudioVariant"
                        enabled: insp.lastVariant() !== ""
                        onClicked: {
                            if (insp.audio.swapClipSource(
                                insp.projectId, insp.timeline.selectedClipId, insp.lastVariant()))
                                insp.timeline.refresh();
                        }
                    }

                    // ---- sobreposicao (Onda 6) -----------------------
                    // So aparece quando o clipe e da trilha overlay.
                    Separador { visible: insp.isOverlay() }
                    Titulo { text: "Sobreposição"; visible: insp.isOverlay() }
                    Dica {
                        visible: insp.isOverlay()
                        text: "Posição, tamanho, opacidade e entrada da imagem/vídeo sobre o quadro."
                        Layout.fillWidth: true
                    }

                    Repeater {
                        model: insp.overlayFields()
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            LinhaRotulo {
                                rotulo: insp.overlayLabel(modelData.key)
                                valor: insp.overlayText(modelData.key)
                            }
                            PvsSlider {
                                Layout.fillWidth: true
                                from: modelData.min
                                to: modelData.max
                                // Os campos tem unidades diferentes (fracao, graus,
                                // porcentagem); o passo vem do proprio core.
                                stepSize: (modelData.max - modelData.min) / 100.0
                                value: insp.currentOverlay(modelData.key)
                                onMoved: insp.timeline.setOverlayField(
                                    insp.timeline.selectedClipId, modelData.key, value)
                            }
                        }
                    }

                    // Um unico combo de entrada: antes existiam dois blocos
                    // "Entrada" identicos, e o segundo sobrescrevia o primeiro.
                    RowLayout {
                        visible: insp.isOverlay()
                        Layout.fillWidth: true
                        spacing: 8
                        Label {
                            text: "Entrada"
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }
                        ComboBox {
                            Layout.fillWidth: true
                            model: insp.overlayAnimations()
                            currentIndex: Math.max(0, model.indexOf(insp.currentOverlay("overlayAnimation")))
                            onActivated: insp.timeline.setOverlayAnimation(
                                insp.timeline.selectedClipId, currentText)
                        }
                    }
                }

                // ---- cor do projeto ----------------------------------
                // Sem clipe selecionado o painel de cor continua util: ele age
                // no projeto inteiro, nao no clipe.
                Separador {}
                Titulo { text: "Cor do projeto" }
                Dica {
                    text: "Vale para o render inteiro, não só para o clipe selecionado."
                    Layout.fillWidth: true
                }
                GradePanel {
                    controller: insp.grade
                    Layout.fillWidth: true
                }
            }
        }
    }

    function silencios() {
        if (!insp.audio || !insp.audio.analysis) return [];
        var analysis = insp.audio.analysis;
        if (analysis.projectId !== insp.projectId || analysis.assetId !== insp.assetId() ||
                analysis.audioStream !== insp.selectedAudioStream() ||
                analysis.mediaKey !== insp.currentMediaKey()) return [];
        return analysis.silences || [];
    }
    function hasAudio() {
        return insp.clip !== null && !!insp.clip.assetId && insp.timeline.clipHasAudio(insp.timeline.selectedClipId);
    }

    // -- sobreposicao (Onda 6) -----------------------------------------
    function isOverlay() {
        return insp.clip !== null && insp.clip.track === "overlay";
    }
    function overlayFields() {
        // Faixas e defaults vem do core; a UI so desenha.
        if (!isOverlay()) return [];
        var r = insp.timeline.overlayFields(insp.timeline.selectedClipId);
        return (r && r.fields) ? r.fields : [];
    }
    function overlayAnimations() {
        if (!isOverlay()) return ["none"];
        var r = insp.timeline.overlayFields(insp.timeline.selectedClipId);
        return (r && r.animations) ? r.animations : ["none"];
    }
    function currentOverlay(key) {
        if (!insp.clip) return 0;
        var value = insp.clip[key];
        return value === undefined ? 0 : value;
    }
    readonly property var overlayLabels: ({
        "overlayX": "Posição X",
        "overlayY": "Posição Y",
        "overlayScale": "Largura",
        "overlayOpacity": "Opacidade",
        "overlayRotation": "Rotação"
    })
    function overlayLabel(key) {
        return overlayLabels[key] || key;
    }
    function overlayText(key) {
        var value = currentOverlay(key);
        if (key === "overlayAnimation") return String(value);
        if (key === "overlayRotation") return Math.round(value) + "°";
        if (key === "overlayX" || key === "overlayY") return value.toFixed(2);
        return Math.round(value * 100) + "%";
    }
    function assetId() {
        return insp.clip ? (insp.clip.assetId || "") : "";
    }
    function lastVariant() {
        // Variante mais recente derivada do asset atual (sourceAssetId).
        var found = "";
        if (!insp.media) return found;
        var assets = insp.media.assets || [];
        var current = null;
        for (var j = 0; j < assets.length; j++)
            if (assets[j].assetId === assetId()) current = assets[j];
        if (current === null) return found;
        for (var i = 0; i < assets.length; i++) {
            if (assets[i].sourceAssetId === assetId() &&
                (assets[i].sourceAudioStream === undefined || assets[i].sourceAudioStream === null
                    ? 0 : assets[i].sourceAudioStream) === selectedAudioStream() &&
                (assets[i].sourceMediaKey === undefined || assets[i].sourceMediaKey === null
                    ? !current.mediaGeneration : assets[i].sourceMediaKey === current.mediaKey))
                found = assets[i].assetId;
        }
        return found;
    }
    function currentMediaKey() {
        var assets = insp.media ? (insp.media.assets || []) : [];
        for (var i = 0; i < assets.length; i++)
            if (assets[i].assetId === assetId()) return assets[i].mediaKey || "";
        return "";
    }
    function fmtT(s) {
        s = Math.max(0, s || 0);
        var m = Math.floor(s / 60);
        var sec = (s % 60).toFixed(1);
        return m + ":" + (sec < 10 ? "0" + sec : sec);
    }
}
