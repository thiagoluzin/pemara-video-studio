import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    readonly property var info: controller.mediaDependencies || ({})
    objectName: "mediaDependenciesDialog"
    title: "Ferramentas de mídia"
    modal: true
    width: Math.min(640, parent ? parent.width - 2 * Theme.pad : 640)
    height: Math.min(490, parent ? parent.height - 2 * Theme.pad : 490)
    padding: Theme.pad
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.line; border.width: 1 }
    ColumnLayout {
        anchors.fill: parent
        spacing: 12
        ScrollView {
            id: details
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            Column {
                width: details.availableWidth
                spacing: 12
                Label {
                    width: parent.width
                    text: dialog.info.checking ? "Verificando as ferramentas…"
                        : dialog.info.ready ? "FFmpeg e FFprobe estão prontos."
                        : "Para importar, preparar a prévia e exportar, o editor precisa de FFmpeg e FFprobe. Você pode continuar abrindo e configurando projetos enquanto resolve isso."
                    wrapMode: Text.Wrap
                    color: Theme.text
                }
                Repeater {
                    model: dialog.info.items || []
                    delegate: Label {
                        required property var modelData
                        width: parent.width
                        text: modelData.label + ": " + (modelData.available ? "pronto" : modelData.status === "checking" ? "verificando" : modelData.detail)
                            + (modelData.version ? "\n" + modelData.version : "")
                            + (modelData.path ? "\n" + modelData.path : "")
                        wrapMode: Text.WrapAnywhere
                        color: Theme.text
                    }
                }
                Label {
                    width: parent.width
                    text: "1. Obtenha uma distribuição para Windows com ffmpeg.exe e ffprobe.exe.\n2. Adicione a pasta que contém os dois arquivos ao PATH do Windows.\n3. Reinicie o editor e use Verificar."
                    wrapMode: Text.Wrap
                    color: Theme.text
                }
                Label {
                    width: parent.width
                    text: "O site oficial do FFmpeg indica distribuições para Windows. O editor não instala programas nem altera o PATH automaticamente. IA e placa NVIDIA são opcionais."
                    wrapMode: Text.Wrap
                    color: Theme.muted
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            PvsButton {
                objectName: "openFFmpegDownloads"
                text: "Site oficial"
                onClicked: Qt.openUrlExternally("https://ffmpeg.org/download.html")
            }
            Item { Layout.fillWidth: true }
            PvsButton {
                objectName: "refreshMediaDependencies"
                text: "Verificar"
                enabled: !dialog.info.checking
                onClicked: dialog.controller.refreshMediaDependencies()
            }
            PvsButton {
                objectName: "closeMediaDependencies"
                text: "Fechar"
                onClicked: dialog.close()
            }
        }
    }
}
