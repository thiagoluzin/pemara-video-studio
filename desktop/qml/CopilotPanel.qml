import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Copiloto (Fase 6, secao 99): parte estrutural, nao chat solto.
// Assistido propoe e espera [Aplicar]; automatico aplica reversivel.
// O agente nunca controla a tela (secao 46): so acoes estruturadas.
//
// Vive na aba "Copiloto" do painel Ferramentas, entao nao repete o titulo.
Item {
    id: cop
    required property var controller

    property var setup: null

    function describeAction(action) {
        const names = {rename_project: "Renomear projeto", add_text: "Adicionar texto",
            trim_clip: "Aparar mídia", move_clip: "Mover clipe", set_volume: "Ajustar volume",
            delete_clip: "Excluir clipe", split_clip: "Dividir clipe", set_speed: "Ajustar velocidade",
            add_transition: "Adicionar transição", clear_transition: "Remover transição",
            set_effect: "Ajustar efeito", clear_effects: "Remover efeitos", reorder_clip: "Reordenar clipe"};
        const labels = {clipId: "Clipe", name: "Nome", text: "Texto", start: "Início (s)", end: "Fim (s)",
            duration: "Duração (s)", volume: "Ganho", order: "Ordem na faixa (a partir de 0)",
            atSeconds: "Posição dentro do clipe (s)", speed: "Velocidade", transitionType: "Transição",
            transitionDuration: "Duração da transição (s)", effectType: "Efeito", effectValue: "Valor"};
        let lines = [names[action.type] || ("Ação inválida: " + action.type)];
        Object.keys(action).forEach(function(key) {
            if (key !== "type" && action[key] !== null && action[key] !== undefined)
                lines.push((action.type === "trim_clip" && key === "start" ? "Entrada na fonte (s)" :
                    action.type === "trim_clip" && key === "end" ? "Saída na fonte (s)" : (labels[key] || key)) + ": " + action[key]);
        });
        if (action.type === "add_text") {
            if (action.start === undefined || action.start === null) lines.push("Início (s): 0");
            if (action.duration === undefined || action.duration === null) lines.push("Duração (s): 3");
        }
        if (action.type === "split_clip" && (action.atSeconds === undefined || action.atSeconds === null))
            lines.push("Posição: metade da duração de saída do clipe");
        if (action.type === "add_transition") {
            if (!action.transitionType) lines.push("Transição: fade");
            if (action.transitionDuration === undefined || action.transitionDuration === null) lines.push("Duração da transição (s): 0.6");
        }
        return lines.join("\n");
    }

    Component.onCompleted: cop.setup = cop.controller.assistantStatus()

    Connections {
        target: typeof settingsController !== "undefined" ? settingsController : null
        function onSettingsChanged() {
            cop.setup = cop.controller.assistantStatus();
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: "Autonomia"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
            Item { Layout.fillWidth: true }
            ComboBox {
                Layout.preferredWidth: 130
                model: ["assistido", "automatico", "autonomo"]
                currentIndex: cop.controller.autonomy === "autonomo" ? 2 : cop.controller.autonomy === "automatico" ? 1 : 0
                onActivated: (i) => cop.controller.setAutonomy(i === 2 ? "autonomo" : i === 1 ? "automatico" : "assistido")
            }
        }

        Label {
            visible: cop.setup !== null && !cop.setup.configured
            text: cop.setup !== null && cop.setup.disabled
                ? "IA desligada por configuração. A edição manual continua disponível."
                : "IA ainda não configurada — abra o assistente de instalação."
            color: Theme.yellow
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            visible: cop.setup !== null && cop.setup.configured
            text: (cop.setup !== null ? cop.setup.providerLabel : "") + " · " + (cop.setup !== null ? cop.setup.model : "")
                  + " · " + ({checking:"consultando modelos", listed:"modelos listados; resposta não verificada", catalog:"catálogo; conexão não verificada", empty:"servidor sem modelos", unavailable:"conexão indisponível", unknown:"conexão não verificada"}[cop.setup ? cop.setup.connectionState : "unknown"] || "conexão não verificada")
            color: Theme.muted
            font.pixelSize: 10
            elide: Text.ElideMiddle
            Layout.fillWidth: true
        }

        Label {
            objectName: "copilotDataDisclosure"
            visible: cop.setup !== null && cop.setup.configured && text !== ""
            text: cop.setup ? (cop.setup.dataDisclosure || "") : ""
            color: Theme.muted
            font.pixelSize: 10
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        ListView {
            id: chat
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 6
            model: cop.controller.messages
            onCountChanged: chat.positionViewAtEnd()
            delegate: Rectangle {
                width: chat.width
                // Bolha do usuario em azul, do copiloto em surface2 — mesma
                // separacao visual do `.editor-msg` do web.
                color: modelData.role === "user" ? Theme.bubbleUser : Theme.surface2
                border.width: 1
                border.color: modelData.role === "user" ? Theme.accent2 : Theme.lineSoft
                radius: Theme.radiusSm
                implicitHeight: texto.implicitHeight + 16
                Label {
                    id: texto
                    anchors.fill: parent
                    anchors.margins: 8
                    text: modelData.text
                    wrapMode: Text.Wrap
                    color: Theme.text
                    font.pixelSize: Theme.fontSm
                }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: cop.controller.messages.length === 0
            text: "Descreva o que você quer fazer com o material. O copiloto " +
                  "propõe as ações e você aprova antes de qualquer alteração."
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            wrapMode: Text.Wrap
        }

        // cartão de proposta (incerteza/risco também exigem revisão no automático)
        Rectangle {
            Layout.fillWidth: true
            visible: Object.keys(cop.controller.proposal).length > 0
            color: Theme.warnSurface
            radius: Theme.radiusSm
            border.color: Theme.yellow
            border.width: 1
            implicitHeight: proposta.implicitHeight + 16
            ColumnLayout {
                id: proposta
                anchors.fill: parent
                anchors.margins: 8
                spacing: 6
                Label {
                    text: "Proposta — nada foi aplicado ainda"
                    color: Theme.yellow
                    font.bold: true
                    font.pixelSize: Theme.fontSm
                    Layout.fillWidth: true
                }
                Repeater {
                    model: cop.controller.proposal.actions || []
                    delegate: Label {
                        required property var modelData
                        required property int index
                        objectName: "copilotAction_" + index
                        text: (index + 1) + ". " + cop.describeAction(modelData)
                        textFormat: Text.PlainText
                        color: Theme.text
                        font.pixelSize: Theme.fontXs
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
                Label {
                    objectName: "copilotReviewNotice"
                    visible: !!cop.controller.proposal.requiresReview
                    text: cop.controller.proposal.reviewMessage || "Revise esta proposta antes de aplicar."
                    Layout.fillWidth: true
                    color: Theme.yellow
                    font.pixelSize: Theme.fontXs
                    wrapMode: Text.Wrap
                }
                // O modelo as vezes responde so com texto: nao ha o que
                // aplicar. Sem este aviso o botao existia e o "Aplicar"
                // estourava um erro cru de validador.
                Label {
                    visible: (cop.controller.proposal.actions || []).length === 0
                    text: "O copiloto não propôs nenhuma ação. Peça uma edição concreta (ex.: \"corte os 3 primeiros segundos\")."
                    color: Theme.muted
                    font.pixelSize: Theme.fontXs
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                RowLayout {
                    spacing: 6
                    PvsButton {
                        text: "Aplicar"
                        small: true
                        variant: "primary"
                        enabled: (cop.controller.proposal.actions || []).length > 0
                        onClicked: cop.controller.applyProposal()
                    }
                    PvsButton {
                        text: "Descartar"
                        small: true
                        onClicked: cop.controller.discardProposal()
                    }
                }
            }
        }

        Label {
            visible: cop.controller.busy
            text: cop.controller.statusText
            color: Theme.accent2
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            TextField {
                id: prompt
                objectName: "copilotPrompt"
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeight
                placeholderText: "Ex.: corte essa pausa"
                enabled: !cop.controller.busy && cop.setup !== null && cop.setup.configured
                onAccepted: send()
            }
            PvsButton {
                objectName: "copilotSend"
                text: "➤"
                variant: "primary"
                enabled: !cop.controller.busy && cop.setup !== null && cop.setup.configured && prompt.text.trim() !== ""
                onClicked: send()
            }
            PvsButton {
                text: "✕"
                visible: cop.controller.busy
                onClicked: cop.controller.cancelRequest()
            }
        }
    }

    function send() {
        if (cop.controller.sendInstruction(prompt.text, cop.setup ? (cop.setup.transportToken || "") : ""))
            prompt.text = "";
    }
}
