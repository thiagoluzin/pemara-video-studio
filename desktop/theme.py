"""Paleta escura do Pemara Video Studio.

Os valores saem de `legacy/web_frontend/assets/editor-layout.css` — o ultimo
CSS que o `editor.html` carrega, entao e ele que manda na paleta do editor.
A janela nativa e o frontend antigo tem de parecer o MESMO programa: quem
migrou nao deveria sentir que trocou de aplicativo.

Espelhado em `desktop/qml/Theme.qml` (que o QML usa para as cores que a
paleta do Qt nao alcanca: fundos de painel, chips, gradiente do preview).
Mexer num tom exige mexer nos dois arquivos.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

# ---- superficies ---------------------------------------------------------
BG = "#0c1017"
SURFACE = "#151b25"
SURFACE_2 = "#1e2836"
SURFACE_3 = "#26313f"

# ---- linhas --------------------------------------------------------------
LINE = "#394658"
LINE_SOFT = "#2a3443"

# ---- texto ---------------------------------------------------------------
TEXT = "#f1f5fb"
MUTED = "#b2bdce"
DISABLED = "#6b7686"

# ---- acentos -------------------------------------------------------------
ACCENT = "#ff9850"
ACCENT_STRONG = "#ff7a1a"
ACCENT_INK = "#151007"
LINK = "#40b3ff"
GREEN = "#36d399"
RED = "#ff5c5c"
YELLOW = "#f6c453"


def build_palette() -> QPalette:
    """Paleta escura para o style Fusion.

    Fusion e dirigido por paleta: acertando aqui, ComboBox, Slider, TextField,
    ScrollBar, CheckBox, ToolTip e afins ficam escuros sem QML nenhum. O que a
    paleta NAO resolve e o botao `highlighted` (o Fusion pinta com a cor de
    botao, nao com o acento) — esses usam `PvsButton` com `variant: primary`.
    """
    pal = QPalette()

    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(SURFACE))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(SURFACE_2))
    pal.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(MUTED))
    pal.setColor(QPalette.ColorRole.Button, QColor(SURFACE_2))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.BrightText, QColor(RED))

    # Selecao: laranja com tinta escura, igual ao `::selection` do web.
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(ACCENT_INK))

    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(SURFACE_2))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))

    # `Light`/`Midlight`/`Dark`/`Mid`/`Shadow` desenham as bordas e os relevos
    # do Fusion. Se ficarem claros (padrao do sistema) o app sai com um contorno
    # branco em volta de cada controle.
    pal.setColor(QPalette.ColorRole.Light, QColor(SURFACE_3))
    pal.setColor(QPalette.ColorRole.Midlight, QColor(LINE_SOFT))
    pal.setColor(QPalette.ColorRole.Mid, QColor(LINE))
    pal.setColor(QPalette.ColorRole.Dark, QColor(LINE_SOFT))
    pal.setColor(QPalette.ColorRole.Shadow, QColor("#04080c"))

    # Links (a tela de Configuracoes mostra a URL da chave de API).
    pal.setColor(QPalette.ColorRole.Link, QColor(LINK))
    pal.setColor(QPalette.ColorRole.LinkVisited, QColor(LINK))

    # Desabilitado: sem isto o Fusion apaga o texto ate sumir no fundo escuro.
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button,
                 QColor(SURFACE))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base,
                 QColor(SURFACE))

    # Qt 6.6+: alguns controles leem `Accent` diretamente.
    accent_role = getattr(QPalette.ColorRole, "Accent", None)
    if accent_role is not None:
        pal.setColor(accent_role, QColor(ACCENT))

    return pal
