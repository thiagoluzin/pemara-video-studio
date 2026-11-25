import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Painel de Historico (item 294). Fala SOMENTE com `timeline`
// (TimelineController): lista as acoes da pilha de desfazer/refazer e salta
// para o estado clicado (desfaz ou refaz o que for preciso).
//
// O estado 0 e o inicial; os estados a frente do atual aparecem esmaecidos
// porque ainda existem no "refazer" -- o usuario ve para onde pode voltar.
PvsPanel {
    id: historico
    required property var timeline

    readonly property var acoes: historico.timeline ? historico.timeline.historyItems : []
    readonly property int posicao: historico.timeline ? historico.timeline.historyIndex : 0
    readonly property string recoveryMessage: historico.timeline ? (historico.timeline.historyRecoveryMessage || "") : ""

    title: "Histórico"
    subtitle: historico.recoveryMessage ? "Recuperação necessária · histórico preservado"
              : historico.timeline === null || historico.timeline === undefined
              ? "Indisponível"
              : (historico.acoes.length - 1) + " ação(ões) · passo " + historico.posicao

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        PvsButton {
            id: btDesfazer
            objectName: "historyUndo"
            Layout.fillWidth: true
            text: "Desfazer"
            small: true
            enabled: !historico.recoveryMessage && historico.posicao > 0
            onClicked: historico.timeline.undoLast()
        }
        PvsButton {
            id: btRefazer
            objectName: "historyRedo"
            Layout.fillWidth: true
            text: "Refazer"
            small: true
            enabled: historico.timeline !== null
                     && !historico.recoveryMessage
                     && historico.posicao < historico.acoes.length - 1
            onClicked: historico.timeline.redoLast()
        }
    }

    Label {
        objectName: "historyRecoveryNotice"
        Layout.fillWidth: true
        visible: !!historico.recoveryMessage
        text: historico.recoveryMessage
        color: Theme.yellow
        font.pixelSize: Theme.fontXs
        wrapMode: Text.Wrap
    }

    Label {
        Layout.fillWidth: true
        visible: historico.acoes.length <= 1
        text: "Nenhuma ação ainda. Edite a timeline e as ações aparecem aqui."
        color: Theme.muted
        font.pixelSize: Theme.fontXs
        wrapMode: Text.Wrap
    }

    ListView {
        id: listaHistorico
        objectName: "historicoLista"
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 2
        visible: historico.acoes.length > 1
        model: historico.acoes
        ScrollBar.vertical: ScrollBar {}
        delegate: PvsButton {
            id: linha
            objectName: "historicoItem"
            required property var modelData
            width: ListView.view.width
            small: true
            checkable: true
            checked: modelData.index === historico.posicao
            text: (modelData.index === 0 ? "0. " : modelData.index + ". ") + modelData.label
            ToolTip.text: modelData.current ? "Estado atual" : "Ir para este estado"
            ToolTip.visible: hovered
            enabled: !historico.recoveryMessage
            onClicked: historico.timeline.jumpHistory(modelData.index)
        }
    }
}
