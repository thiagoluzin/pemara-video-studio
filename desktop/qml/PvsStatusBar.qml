import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Item 412: barra de estado (fps, resolucao, proxy, render, GPU, cache).
// Só apresenta: cada rotulo e um Property de um controller (secao 120 —
// o QML nao calcula nada). `controller` e OPCIONAL: sem projeto (ou num
// teste que nao registra o controlador) os rotulos ficam com "—" em vez
// de derrubar a janela com um erro de binding.
Rectangle {
    id: bar
    objectName: "statusBar"
    property var controller: null
    property var exportCtl: null

    height: 26
    color: Theme.surface

    // Vazio/ausente vira "—": a barra nunca mostra campo em branco.
    function valor(propriedade) {
        if (!bar.controller)
            return "—";
        var texto = bar.controller[propriedade];
        return texto ? String(texto) : "—";
    }

    // O estado de render vem do ExportController (ligado em Main.qml).
    function rotuloRender() {
        var estado = bar.exportCtl ? bar.exportCtl.state : "";
        if (estado === "working")
            return "Render: processando";
        if (estado === "done")
            return "Render: pronto";
        if (estado === "failed")
            return "Render: falhou";
        return "Render: ocioso";
    }

    Rectangle {
        anchors.top: parent.top
        width: parent.width
        height: 1
        color: Theme.lineSoft
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.pad
        anchors.rightMargin: Theme.pad
        spacing: 18

        Label {
            objectName: "statusResolucao"
            text: bar.valor("resolution")
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            objectName: "statusFps"
            text: bar.valor("fps")
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            objectName: "statusProxy"
            text: bar.controller && bar.controller.proxy ? bar.controller.proxy : "Proxy: —"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            objectName: "statusRender"
            text: bar.rotuloRender()
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            objectName: "statusGpu"
            text: bar.controller && bar.controller.gpu ? bar.controller.gpu : "GPU: —"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }
        Label {
            objectName: "statusCache"
            text: bar.controller && bar.controller.cache ? bar.controller.cache : "Cache: —"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
        }

        Item {
            Layout.fillWidth: true
        }
    }
}
