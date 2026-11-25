import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

// Navegador de efeitos (itens 76 e 61 do plano).
//
// Seis separadores como o plano pede -- Video Effects, Audio Effects,
// Transitions, Presets, Favorites, Custom -- com busca instantanea.
//
// Duas decisoes que valem dizer:
//
// 1. **A aba de audio diz o que AINDA falta.** Os dezoito efeitos do item 61
//    chegaram; classificacao por tipo, Enhance Speech, ducking, remix e
//    deteccao de batida sao os itens 62-67. Uma aba sem a nota deixaria o
//    usuario procurando o que nao existe.
// 2. **Favorito que nao existe mais aparece riscado, nao some.** Um efeito
//    pode sair do registro numa atualizacao; o favorito continua apontando
//    para o vazio e o usuario tem de ver isso, nao descobrir que o favorito
//    evaporou.
//
// O navegador nao monta o catalogo: ele le `timeline.browserLibrary`, que ja
// vem com rotulo, categoria e o estado da estrela resolvidos no Python. Assim
// nao ha duas verdades sobre o que existe.
PvsPanel {
    id: navegador

    flat: true

    property var timeline: null
    property var grade: null

    // Aba atual: videoEffects | audioEffects | transitions | presets | favorites | custom
    property string aba: "videoEffects"
    property string busca: ""
    property string nomePreset: ""
    // Ultimo item clicado: e o que o botao de exportar leva.
    property var escolhido: null
    property string aviso: ""

    readonly property var biblioteca: navegador.timeline ? navegador.timeline.browserLibrary : ({})
    readonly property string alvo: navegador.timeline ? navegador.timeline.selectedClipId : ""
    readonly property bool temClipes: navegador.alvo !== "" && navegador.alvo !== undefined

    readonly property var abas: [
        { id: "videoEffects", label: "Vídeo" },
        { id: "audioEffects", label: "Áudio" },
        { id: "transitions", label: "Transições" },
        { id: "presets", label: "Presets" },
        { id: "favorites", label: "Favoritos" },
        { id: "custom", label: "Meus" }
    ]

    function lista() {
        var bruto = (navegador.biblioteca && navegador.biblioteca[navegador.aba])
            ? navegador.biblioteca[navegador.aba] : [];
        var termo = navegador.busca.trim().toLowerCase();
        if (termo === "")
            return bruto;
        return bruto.filter(function (item) {
            return (item.label || "").toLowerCase().indexOf(termo) >= 0
                || (item.id || "").toLowerCase().indexOf(termo) >= 0
                || (item.sub || "").toLowerCase().indexOf(termo) >= 0;
        });
    }

    function nota() {
        if (!navegador.biblioteca || !navegador.biblioteca.notas)
            return "";
        return navegador.biblioteca.notas[navegador.aba] || "";
    }

    // Aplica no clipe selecionado. O tipo vem no proprio item: a aba de
    // favoritos mistura efeito, transicao e preset.
    function aplicar(item) {
        if (!navegador.timeline || !item || item.aplicavel === false)
            return;
        navegador.escolhido = item;
        if (!navegador.temClipes) {
            navegador.aviso = "Selecione um clipe na timeline primeiro.";
            return;
        }
        if (item.kind === "effect") {
            navegador.timeline.addRegistryEffect(navegador.alvo, item.id);
            return;
        }
        if (item.kind === "audioEffect") {
            navegador.timeline.addAudioEffect(navegador.alvo, item.id);
            return;
        }
        if (item.kind === "transition") {
            navegador.timeline.setClipTransition(
                navegador.alvo, item.id, 0.6, "", "end", "linear");
            return;
        }
        if (item.kind === "preset") {
            if (item.gradePreset !== "" && item.gradePreset !== undefined) {
                if (navegador.grade)
                    navegador.grade.applyPreset(item.gradePreset);
                return;
            }
            navegador.timeline.applyPresetToClip(navegador.alvo, item.id, "substituir");
        }
    }

    function estrela(item) {
        if (!navegador.timeline || !item)
            return;
        navegador.timeline.toggleFavorite(item.kind, item.id);
    }

    Connections {
        target: navegador.timeline
        function onInfoOccurred(message) { navegador.aviso = message; }
    }
    Label {
        objectName: "browserInvalidPresets"
        Layout.fillWidth: true
        visible: text !== ""
        text: (navegador.biblioteca.invalidos || []).map(function(item) {
            return item.arquivo + ": " + item.motivo;
        }).join("\n")
        color: Theme.yellow
        wrapMode: Text.WordWrap
    }

    // -- busca ------------------------------------------------------------
    TextField {
        objectName: "browserBusca"
        Layout.fillWidth: true
        placeholderText: "Buscar…"
        text: navegador.busca
        onTextChanged: navegador.busca = text
    }

    // -- separadores ------------------------------------------------------
    Flow {
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: navegador.abas
            PvsButton {
                objectName: "browserAba_" + modelData.id
                small: true
                checkable: true
                text: modelData.label
                checked: navegador.aba === modelData.id
                onClicked: {
                    navegador.aba = modelData.id;
                    navegador.aviso = "";
                }
            }
        }
    }

    Label {
        objectName: "browserNota"
        Layout.fillWidth: true
        visible: navegador.nota() !== ""
        text: navegador.nota()
        color: Theme.muted
        font.pixelSize: Theme.fontXs
        wrapMode: Text.WordWrap
    }

    Label {
        objectName: "browserAviso"
        Layout.fillWidth: true
        visible: navegador.aviso !== ""
        text: navegador.aviso
        color: Theme.yellow
        font.pixelSize: Theme.fontXs
        wrapMode: Text.WordWrap
    }

    // -- resultados -------------------------------------------------------
    ListView {
        objectName: "browserLista"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: navegador.lista()
        spacing: 4
        ScrollBar.vertical: ScrollBar {}

        delegate: Rectangle {
            required property var modelData
            objectName: "browserItem_" + modelData.id
            width: ListView.view.width
            height: 44
            radius: 8
            color: linhaHover.hovered ? Theme.surface2 : "transparent"
            border.width: 1
            border.color: linhaHover.hovered ? Theme.line : Theme.lineSoft
            opacity: modelData.aplicavel === false ? 0.55 : 1.0

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 6
                spacing: 8

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Label {
                        Layout.fillWidth: true
                        text: modelData.label
                        color: modelData.aplicavel === false ? Theme.muted : Theme.text
                        font.pixelSize: Theme.fontSm
                        elide: Text.ElideRight
                    }
                    Label {
                        Layout.fillWidth: true
                        text: modelData.aplicavel === false
                            ? (modelData.motivo || "indisponível")
                            : (modelData.sub || "")
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                        elide: Text.ElideRight
                    }
                }

                // Estrela: Rectangle + MouseArea, como os botoes do Inspector
                // -- um Button do Qt nao tem MouseArea filho e o teste nao
                // consegue acionar o `clicked` pela arvore visual.
                Rectangle {
                    objectName: "browserFav_" + modelData.id
                    Layout.preferredWidth: 26
                    Layout.preferredHeight: 26
                    radius: 13
                    color: estrelaHover.hovered ? Theme.surface3 : "transparent"
                    border.width: 1
                    border.color: modelData.favorito ? Theme.accent : Theme.lineSoft

                    Text {
                        anchors.centerIn: parent
                        text: modelData.favorito ? "★" : "☆"
                        color: modelData.favorito ? Theme.accent : Theme.muted
                        font.pixelSize: Theme.fontSm
                    }

                    MouseArea {
                        id: estrelaHover
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: navegador.estrela(modelData)
                    }
                }
            }

            MouseArea {
                id: linhaHover
                anchors.fill: parent
                anchors.rightMargin: 44
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: navegador.aplicar(modelData)
            }
        }
    }

    Label {
        objectName: "browserVazio"
        Layout.fillWidth: true
        visible: navegador.lista().length === 0
        text: navegador.busca !== ""
            ? "Nada encontrado para \"" + navegador.busca + "\"."
            : "Nada neste separador."
        color: Theme.muted
        font.pixelSize: Theme.fontSm
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
    }

    // -- salvar a pilha do clipe como preset ------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        TextField {
            objectName: "browserNomePreset"
            Layout.fillWidth: true
            placeholderText: "Nome do preset"
            text: navegador.nomePreset
            onTextChanged: navegador.nomePreset = text
        }
        PvsButton {
            objectName: "browserSalvar"
            small: true
            variant: "primary"
            text: "Salvar pilha"
            enabled: navegador.temClipes && navegador.nomePreset.trim() !== ""
            onClicked: {
                if (navegador.timeline.savePresetFromClip(
                        navegador.alvo, navegador.nomePreset)) {
                    navegador.nomePreset = "";
                    navegador.aba = "custom";
                }
            }
        }
    }

    // -- compartilhar -----------------------------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        PvsButton {
            objectName: "browserExportar"
            small: true
            text: "Exportar…"
            enabled: navegador.escolhido !== null
                && navegador.escolhido.kind === "preset"
            onClicked: salvarDialog.open()
        }
        PvsButton {
            objectName: "browserImportar"
            small: true
            text: "Importar…"
            onClicked: abrirDialog.open()
        }
        Item { Layout.fillWidth: true }
    }

    FileDialog {
        id: salvarDialog
        objectName: "presetExportDialog"
        title: "Exportar preset"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "pvs.json"
        nameFilters: ["Preset do Pemara (*.pvs.json)", "Todos (*)"]
        onAccepted: {
            if (navegador.escolhido !== null)
                navegador.timeline.exportPreset(navegador.escolhido.id, selectedFile);
        }
    }

    FileDialog {
        id: abrirDialog
        objectName: "presetImportDialog"
        title: "Importar preset"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Preset do Pemara (*.pvs.json)", "Todos (*)"]
        onAccepted: {
            if (navegador.timeline.importPreset(selectedFile))
                navegador.aba = "custom";
        }
    }
}
