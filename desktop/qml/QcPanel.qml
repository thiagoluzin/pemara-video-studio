import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Painel de Controle de Qualidade (item 351). Fala SOMENTE com `media`.
//
// Roda as checagens do core (offline, proxies, fontes, buracos, tamanho,
// ganho) e, em "profundo", mede a luma dos videos (abre o arquivo). Cada
// categoria mostra a contagem e a lista do que foi achado.
PvsPanel {
    id: qc
    required property var media

    property var relatorio: ({})
    property bool profundo: false

    title: "Controle de Qualidade"
    subtitle: qc.relatorio && qc.relatorio.ok !== undefined
              ? (qc.relatorio.ok ? "Tudo certo" : "Problemas encontrados")
              : "Antes de exportar"

    function rodar() {
        qc.relatorio = (qc.media ? qc.media.runQualityCheck(qc.profundo) : {}) || {};
    }

    function categorias() {
        if (!qc.relatorio || !qc.relatorio.findings)
            return [];
        return Object.keys(qc.relatorio.findings);
    }

    function rotulo(chave) {
        var nomes = {
            "offlineMedia": "Mídia offline",
            "missingProxies": "Proxies ausentes",
            "missingFonts": "Fontes ausentes",
            "blackGaps": "Buracos (preto)",
            "wrongSequenceSize": "Tamanho da sequência",
            "clippedAudio": "Áudio estourado",
            "overexposure": "Superexposição"
        };
        return nomes[chave] ? nomes[chave] : chave;
    }

    function contar(chave) {
        if (!qc.relatorio || !qc.relatorio.counts)
            return 0;
        return Number(qc.relatorio.counts[chave] || 0);
    }

    function textoDoAchado(item) {
        if (item === null || item === undefined)
            return "";
        if (typeof item === "string")
            return item;
        if (item.name)
            return item.name;
        if (item.clipId)
            return item.clipId;
        return JSON.stringify(item);
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        PvsButton {
            id: btRodar
            text: "Rodar QC"
            variant: "primary"
            Layout.fillWidth: true
            onClicked: qc.rodar()
        }
        CheckBox {
            id: chkProfundo
            text: "Profundo"
            checked: qc.profundo
            onToggled: qc.profundo = checked
            ToolTip.text: "Também mede a luma dos vídeos (mais lento)"
            ToolTip.visible: chkProfundo.hovered
        }
    }

    Label {
        Layout.fillWidth: true
        visible: qc.relatorio && qc.relatorio.ok !== undefined && qc.relatorio.ok
        text: "Nenhum problema encontrado."
        color: Theme.green
        font.pixelSize: Theme.fontSm
    }

    ListView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 8
        visible: qc.relatorio && qc.relatorio.ok === false
        model: qc.categorias()
        ScrollBar.vertical: ScrollBar {}
        delegate: ColumnLayout {
            required property string modelData
            width: ListView.view.width
            spacing: 2

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Label {
                    Layout.fillWidth: true
                    text: qc.rotulo(modelData)
                    color: Theme.text
                    font.pixelSize: Theme.fontSm
                    font.bold: true
                }
                Label {
                    text: String(qc.contar(modelData))
                    color: qc.contar(modelData) > 0 ? Theme.red : Theme.muted
                    font.pixelSize: Theme.fontSm
                }
            }
            Repeater {
                model: (qc.relatorio.findings[modelData] || []).slice(0, 20)
                Label {
                    required property var modelData
                    Layout.fillWidth: true
                    text: "• " + qc.textoDoAchado(modelData)
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                    elide: Text.ElideRight
                }
            }
        }
    }
}
