import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Painel de tarefas (FASE 11): queued/running/completed/failed/canceled
// com progresso real e cancelamento. Le do JobService via controller.
//
// Vive na aba "Trabalhos" do painel Ferramentas, entao nao repete o titulo.
Item {
    id: jobs
    required property var controller
    onVisibleChanged: if (visible && controller) controller.refresh()
    Component.onCompleted: if (visible) controller.refresh()

    // Cor do estado, na mesma familia do resto do tema.
    function corDoStatus(status) {
        if (status === "completed") return Theme.green;
        if (status === "failed") return Theme.red;
        if (status === "canceled") return Theme.muted;
        return Theme.yellow;
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: jobs.controller.activeCount > 0
                      ? jobs.controller.activeCount + " em andamento"
                      : "Nenhuma tarefa em andamento"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
                Layout.fillWidth: true
            }
            PvsButton {
                text: "↻ Atualizar"
                small: true
                variant: "ghost"
                onClicked: jobs.controller.refresh()
            }
        }

        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 6
            model: jobs.controller.jobs
            delegate: Rectangle {
                width: ListView.view.width
                color: Theme.surface2
                radius: Theme.radiusSm
                border.width: 1
                border.color: Theme.lineSoft
                implicitHeight: conteudo.implicitHeight + 16

                RowLayout {
                    id: conteudo
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 8
                    Rectangle {
                        Layout.preferredWidth: 10
                        Layout.preferredHeight: 10
                        Layout.alignment: Qt.AlignTop
                        radius: 5
                        color: jobs.corDoStatus(modelData.status)
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Label {
                            text: modelData.kind + " · " + modelData.status + (modelData.status === "queued" && modelData.queuePosition > 0 ? " · posição " + modelData.queuePosition : "")
                            color: Theme.text
                            font.pixelSize: Theme.fontXs
                            font.bold: true
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Label {
                            visible: modelData.message !== ""
                            text: modelData.message
                            color: Theme.muted
                            font.pixelSize: 10
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Label {
                            objectName: "jobError_" + modelData.jobId
                            visible: modelData.errorCode !== "" || modelData.errorMessage !== ""
                            text: (modelData.errorCode ? "["+modelData.errorCode+"] " : "")
                                  + modelData.errorMessage + (modelData.errorDetails ? "\n"+modelData.errorDetails : "")
                            color: Theme.red
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            font.pixelSize: 10
                        }
                        Label {
                            visible: modelData.dataDisclosure !== ""
                            text: modelData.dataDisclosure
                            color: Theme.muted
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            font.pixelSize: 10
                        }
                        Label {
                            visible: modelData.retryReason !== ""
                            text: modelData.retryReason
                            color: Theme.muted
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            font.pixelSize: 10
                        }
                        ProgressBar {
                            visible: modelData.status === "queued" || modelData.status === "running" || modelData.status === "canceling"
                            Layout.fillWidth: true
                            from: 0
                            to: 100
                            value: modelData.progress
                        }
                    }
                    ColumnLayout {
                        Layout.alignment: Qt.AlignTop
                        PvsButton {
                            text: "✕"
                            small: true
                            variant: "ghost"
                            visible: modelData.status === "queued" || modelData.status === "running"
                            onClicked: jobs.controller.cancelJob(modelData.jobId)
                        }
                        PvsButton {
                            objectName: "retryJob_" + modelData.jobId
                            text: "Repetir"
                            small: true
                            visible: modelData.canRetry
                            onClicked: jobs.controller.retryJob(modelData.jobId)
                        }
                        PvsButton {
                            text: modelData.kind === "assistant-autonomous" ? "Resultado" : "Revisar"
                            small: true
                            visible: modelData.canReview
                            onClicked: jobs.controller.reviewJob(modelData.jobId)
                        }
                    }
                }
            }
        }

        PvsButton {
            text: "Mostrar tarefas anteriores (" + jobs.controller.olderCount + ")"
            visible: jobs.controller.olderCount > 0
            small: true
            onClicked: jobs.controller.loadMore()
        }

        Label {
            Layout.fillWidth: true
            visible: jobs.controller.jobs.length === 0
            text: "As tarefas de render, export e IA aparecem aqui."
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            wrapMode: Text.Wrap
        }
    }
}
