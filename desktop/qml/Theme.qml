pragma Singleton

import QtQuick

// Tokens visuais do Pemara Video Studio.
//
// Espelha `legacy/web_frontend/assets/editor-layout.css` (o ultimo CSS
// carregado pelo editor.html, entao e ele que manda na paleta). A ideia e que
// a janela nativa e o frontend antigo sejam a MESMA interface: quem migrou nao
// deve sentir que trocou de programa.
//
// Regra: nenhum QML escreve cor literal. Se falta um tom, ele nasce aqui.
QtObject {
    // ---- superficies -------------------------------------------------
    readonly property color bg: "#0c1017"
    readonly property color surface: "#151b25"
    readonly property color surface2: "#1e2836"
    readonly property color surface3: "#26313f"
    readonly property color stage: "#080c13"
    readonly property color stageGlow: "#1d2634"

    // ---- linhas ------------------------------------------------------
    readonly property color line: "#394658"
    readonly property color lineSoft: "#2a3443"

    // ---- texto -------------------------------------------------------
    readonly property color text: "#f1f5fb"
    readonly property color muted: "#b2bdce"
    readonly property color trackLabel: "#cad5e5"

    // ---- acentos -----------------------------------------------------
    readonly property color accent: "#ff9850"
    readonly property color accentStrong: "#ff7a1a"
    // Estados do botao primario. Ficam aqui (e nao dentro do PvsButton) porque
    // os botoes escritos a mao em SetupWizard/Settings tambem precisam deles.
    readonly property color accentHover: "#ffab6d"
    readonly property color accentPressed: "#e07f36"
    // Versao "tingida" do accent para fundo de aviso/destaque no escuro.
    readonly property color accentSoft: "#2b1e12"
    // Fundo do cartao de proposta do Copiloto (aviso ambar).
    readonly property color warnSurface: "#2b2513"
    // Bolha do usuario no chat do Copiloto.
    readonly property color bubbleUser: "#17334a"
    // NAO renomear para `onAccent`: o QML le o prefixo `on` como handler de
    // sinal e o arquivo nao compila ("Cannot assign a value to a signal").
    readonly property color accentInk: "#151007"
    readonly property color accent2: "#40b3ff"
    readonly property color green: "#36d399"
    readonly property color red: "#ff5c5c"
    readonly property color yellow: "#f6c453"
    readonly property color danger: "#8f2929"
    readonly property color dangerLine: "#b83b3b"
    readonly property color dangerHover: "#a33333"
    readonly property color dangerPressed: "#6f1f1f"
    // NAO renomear para `onDanger` pelo mesmo motivo de `accentInk`: o prefixo
    // `on` faz o QML ler isto como handler de sinal e o arquivo nao compila.
    readonly property color dangerInk: "#ffffff"
    // Botao primario desabilitado (laranja apagado) e secundario pressionado.
    readonly property color accentDisabled: "#5c4530"
    readonly property color surfacePressed: "#18202b"
    readonly property color violet: "#a78bfa"
    readonly property color focusRing: "#7dd3fc"

    // Selo de tipo de midia (video / audio / imagem) na Biblioteca.
    function kindColor(kind) {
        if (kind === "video") return accent2;
        if (kind === "audio") return green;
        if (kind === "image") return violet;
        return muted;
    }

    // ---- timeline ----------------------------------------------------
    // Fundos das pistas, copiados de `.editor-track` / `.editor-track-label`
    // / `.editor-timeline-ruler` do web.
    readonly property color laneBg: "#070b10"
    readonly property color laneLine: "#1b2431"
    readonly property color trackLabelBg: "#0a1017"

    // ---- feedback de edicao -----------------------------------------
    // Linha do ima: cor propria (nao o accent) porque ela aparece ao lado da
    // borda laranja do clipe selecionado e as duas se confundiriam.
    readonly property color snap: "#ffd166"
    // Retangulo de selecao (arrastar com SHIFT sobre a pista).
    readonly property color marqueeLine: "#ff9850"
    readonly property color marqueeFill: "#33ff9850"
    // Alca de aparar.
    readonly property color trimHandle: "#ffe3c7"
    // Marcador de tempo na regua.
    readonly property color marker: "#40b3ff"
    // Faixa da regiao In/Out na regua.
    readonly property color regionBand: "#3340b3ff"

    // Cores dos clipes, uma a uma do `.editor-timeline-clip[data-track]`.
    // Nao inventar tons: o usuario pediu a MESMA cara do frontend web.
    readonly property var clipPalette: ({
        "video": { bg: "#17334a", line: "#386990", text: "#dceeff" },
        "voice": { bg: "#173c31", line: "#3a876d", text: "#d7fff0" },
        "music": { bg: "#3b3218", line: "#806e38", text: "#fff2ca" },
        "sfx": { bg: "#38203f", line: "#7b4d89", text: "#f6ddff" },
        "text": { bg: "#43291a", line: "#8f5c38", text: "#ffe6d2" },
        "caption": { bg: "#2a2440", line: "#6a5aa8", text: "#e9e2ff" },
        "overlay": { bg: "#1a3346", line: "#3f7fa8", text: "#dff2ff" }
    })
    readonly property var clipPadrao: ({ bg: "#17334a", line: "#386990", text: "#dceeff" })

    function clipStyle(track) {
        return clipPalette[track] || clipPadrao;
    }
    function clipBg(track) { return clipStyle(track).bg; }
    function clipLine(track) { return clipStyle(track).line; }
    function clipText(track) { return clipStyle(track).text; }

    // ---- monitor (Program Monitor, itens 152-156) --------------------
    // Overlays do viewer: margens seguras, guias de terços, grade de
    // transparência e linha de comparação. Tons próprios para não confundir
    // com a borda laranja do clipe selecionado nem com a linha do ímã.
    readonly property color safeAction: "#4ade80"
    readonly property color safeTitle: "#40b3ff"
    readonly property color guideThirds: "#f6c453"
    readonly property color guideCenter: "#ff5c5c"
    readonly property color compareLine: "#f1f5fb"
    readonly property color gridA: "#141b26"
    readonly property color gridB: "#1c2432"

    // Cores padrao da legenda (item 121): fallback quando o estilo da
    // legenda nao define cor (a cor real vem do captionStyle do projeto).
    readonly property color captionText: "#ffffffff"
    readonly property color captionBg: "#000000b2"
    readonly property color captionStroke: "#ff000000"

    // ---- escala & geometria ------------------------------------------
    property real textScale: 1.0
    readonly property real _scale: Math.max(0.9, Math.min(1.5, Number(textScale) || 1.0))
    readonly property int radius: 12
    readonly property int radiusSm: 8
    readonly property int radiusXs: 6
    readonly property int gap: 12
    readonly property int pad: 16
    readonly property int controlHeight: Math.round(36 * Math.max(1.0, _scale))
    readonly property int buttonHeight: Math.round(40 * Math.max(1.0, _scale))
    readonly property int buttonHeightSm: Math.round(32 * Math.max(1.0, _scale))

    // ---- tipografia --------------------------------------------------
    readonly property string fontFamily: "Segoe UI"
    readonly property int fontXs: Math.round(11 * _scale)
    readonly property int fontSm: Math.round(12 * _scale)
    readonly property int fontMd: Math.round(13 * _scale)
    readonly property int fontLg: Math.round(15 * _scale)
    readonly property int fontTitle: Math.round(20 * _scale)

    // ---- sombra (usada como borda dupla no Qt: nao ha blur barato) ----
    readonly property color shadow: "#04080c"
}
