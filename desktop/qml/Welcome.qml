import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Welcome / Project Manager (FASE 3): novo, abrir, recentes, excluir.
// Fala SOMENTE com o ProjectController via `controller`.
//
// Aparece no lugar da Previa enquanto nao ha projeto aberto, entao usa o
// mesmo chrome de painel do resto da janela.
PvsPanel {
    id: welcome
    required property var controller

    title: "Projetos recentes"
    subtitle: welcome.controller.recentProjects.length === 0
        ? "Nenhum projeto recente"
        : welcome.controller.recentProjects.length + " projeto(s)"

    Label {
        Layout.fillWidth: true
        visible: welcome.controller.recentProjects.length === 0
        text: "Crie um projeto na barra acima para começar a importar mídia, " +
              "montar a timeline e exportar."
        color: Theme.muted
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
    }

    ListView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 6
        model: welcome.controller.recentProjects
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width
            height: 52
            radius: Theme.radiusSm
            color: "transparent"
            border.width: 1
            border.color: Theme.lineSoft

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 8
                spacing: 8
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Label {
                        text: modelData.name
                        elide: Text.ElideRight
                        color: Theme.text
                        font.pixelSize: Theme.fontMd
                        Layout.fillWidth: true
                    }
                    Label {
                        text: modelData.openedAt
                        color: Theme.muted
                        font.pixelSize: 10
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }
                PvsButton {
                    text: "Abrir"
                    small: true
                    variant: "primary"
                    onClicked: welcome.controller.openProject(modelData.projectId)
                }
            }
        }
    }
}
