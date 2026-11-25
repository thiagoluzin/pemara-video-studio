import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Chrome de painel do Pemara Video Studio.
//
// Espelha `.panel` / `.editor-panel-head` do frontend web: fundo `surface`,
// borda de 1px em `lineSoft`, raio 12, titulo e subtitulo. O conteudo entra
// num ColumnLayout, entao os filhos continuam usando `Layout.fillWidth` /
// `Layout.fillHeight` como ja usavam.
//
//     PvsPanel {
//         title: "Biblioteca"
//         subtitle: "Nenhum projeto aberto"
//         Layout.fillWidth: true
//         ListView { Layout.fillWidth: true; Layout.fillHeight: true; ... }
//     }
//
// Quem precisa de rolagem poe o proprio ScrollView dentro (nao ha modo
// `scrollable`: um ScrollView em volta muda a semantica de `Layout.fillHeight`
// do conteudo e o painel passa a medir errado).
Rectangle {
    id: painel

    property string title: ""
    property string subtitle: ""
    property int padding: Theme.pad
    property int spacing: 10
    // Painel dentro de outro painel (ex.: o Inspector na aba Ferramentas):
    // sem fundo, sem borda e sem recuo, para nao virar caixa dentro de caixa.
    property bool flat: false

    default property alias conteudo: corpo.data

    color: painel.flat ? "transparent" : Theme.surface
    radius: painel.flat ? 0 : Theme.radius
    border.width: painel.flat ? 0 : 1
    border.color: Theme.lineSoft

    // Sem isto o painel mede 0x0 quando o pai o dimensiona pelo tamanho
    // implicito (caso da barra de projeto, que nao tem `fillHeight`): o
    // conteudo continua desenhando, mas por baixo do painel seguinte.
    implicitWidth: coluna.implicitWidth + painel.padding * 2
    implicitHeight: coluna.implicitHeight + painel.padding * 2

    ColumnLayout {
        id: coluna
        anchors.fill: parent
        anchors.margins: painel.flat ? 0 : painel.padding
        spacing: painel.spacing

        ColumnLayout {
            Layout.fillWidth: true
            visible: painel.title !== ""
            spacing: 2
            Label {
                text: painel.title
                visible: painel.title !== ""
                color: Theme.text
                font.pixelSize: Theme.fontLg
                font.bold: true
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Label {
                text: painel.subtitle
                visible: painel.subtitle !== ""
                color: Theme.muted
                font.pixelSize: Theme.fontSm
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }

        ColumnLayout {
            id: corpo
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: painel.spacing
        }
    }
}
