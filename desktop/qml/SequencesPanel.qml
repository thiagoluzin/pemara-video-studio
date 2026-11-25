import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Painel de Sequencias (itens 169-173). Fala SOMENTE com `controller`
// (ProjectController): listar/abrir/renomear/duplicar/apagar, ajustes da
// sequencia e o Sequence Index (planilha clipe x trilha x tempo).
PvsPanel {
    id: seq
    required property var controller

    property string novoNome: ""

    title: "Sequências"
    subtitle: seq.controller === null || seq.controller === undefined
              ? "Indisponível"
              : seq.controller.sequences.length + " sequência(s)"

    function ativa() {
        if (seq.controller === null)
            return null;
        var lista = seq.controller.sequences || [];
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].sequenceId === seq.controller.activeSequenceId)
                return lista[i];
        }
        return null;
    }

    // -- nova sequencia ---------------------------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        TextField {
            id: campoNome
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeight
            placeholderText: "Nome da nova sequência"
            text: seq.novoNome
            onTextChanged: seq.novoNome = text
        }
        PvsButton {
            id: btNova
            text: "Nova"
            variant: "primary"
            onClicked: {
                if (seq.controller.createSequence(seq.novoNome)) {
                    seq.novoNome = "";
                    campoNome.text = "";
                }
            }
        }
    }

    // -- abas de sequencia -------------------------------------------------
    Flow {
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: seq.controller ? seq.controller.sequences : []
            delegate: PvsButton {
                required property var modelData
                small: true
                checkable: true
                checked: modelData.sequenceId === seq.controller.activeSequenceId
                text: modelData.name + " (" + modelData.clipCount + ")"
                ToolTip.text: "Duração " + Number(modelData.duration).toFixed(1) + "s"
                ToolTip.visible: hovered
                onClicked: seq.controller.openSequence(modelData.sequenceId)
            }
        }
    }

    // -- acoes da sequencia ativa -----------------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        enabled: seq.ativa() !== null
        PvsButton {
            id: btDuplicar
            objectName: "duplicateSequenceButton"
            text: "Duplicar"
            small: true
            variant: "secondary"
            onClicked: seq.controller.duplicateSequence(seq.controller.activeSequenceId)
        }
        PvsButton {
            id: btRenomear
            text: "Renomear"
            small: true
            variant: "ghost"
            onClicked: seq.controller.renameSequence(
                seq.controller.activeSequenceId, campoNome.text)
        }
        PvsButton {
            id: btApagar
            text: "Apagar"
            small: true
            variant: "danger"
            onClicked: seq.controller.deleteSequence(seq.controller.activeSequenceId)
        }
    }

    // -- ajustes da sequencia (item 172) ----------------------------------
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        visible: seq.ativa() !== null
        Label {
            text: "Ajustes"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        SpinBox {
            id: spinW
            from: 0
            to: 16384
            stepSize: 16
            value: seq.ativa() && seq.ativa().settings ? Number(seq.ativa().settings.width || 0) : 0
        }
        SpinBox {
            id: spinH
            from: 0
            to: 16384
            stepSize: 16
            value: seq.ativa() && seq.ativa().settings ? Number(seq.ativa().settings.height || 0) : 0
        }
        SpinBox {
            id: spinFps
            from: 1
            to: 240
            value: seq.ativa() && seq.ativa().settings ? Math.round(Number(seq.ativa().settings.fps || 24)) : 24
        }
        PvsButton {
            id: btAplicar
            text: "Aplicar"
            small: true
            variant: "primary"
            onClicked: seq.controller.updateSequenceSettings(
                spinW.value, spinH.value, spinFps.value, "")
        }
    }

    // -- Sequence Index (item 173) ----------------------------------------
    Label {
        Layout.fillWidth: true
        text: "Sequence Index (" + (seq.controller ? seq.controller.sequenceIndex.length : 0) + " clipes)"
        color: Theme.muted
        font.pixelSize: Theme.fontXs
    }

    ListView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 2
        model: seq.controller ? seq.controller.sequenceIndex : []
        ScrollBar.vertical: ScrollBar {}
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width
            height: 22
            color: Theme.surface2
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 6
                anchors.rightMargin: 6
                spacing: 6
                Label {
                    Layout.preferredWidth: 90
                    text: modelData.sequenceName
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                    elide: Text.ElideRight
                }
                Label {
                    Layout.preferredWidth: 54
                    text: modelData.track
                    color: Theme.text
                    font.pixelSize: Theme.fontXs
                }
                Label {
                    Layout.fillWidth: true
                    text: modelData.assetName !== "" ? modelData.assetName : modelData.name
                    color: Theme.text
                    font.pixelSize: Theme.fontXs
                    elide: Text.ElideRight
                }
                Label {
                    text: Number(modelData.start).toFixed(2) + "s"
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                }
            }
        }
    }
}
