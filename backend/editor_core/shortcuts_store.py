"""Atalhos de teclado (item 290) -- nucleo do editor de atalhos.

O mapa padrao mora aqui, com acoes nomeadas (``timeline.split``). O usuario
sobrepoe apenas o que quiser; as sobreposicoes ficam em
``<raiz>/shortcuts.json`` (config do app, nao do projeto). `list_shortcuts`
resolve o efetivo (padrao + overrides) e aponta CONFLITOS -- duas acoes com a
mesma combinacao -- que e o que o painel precisa mostrar em vermelho.

Sem Qt e sem FFmpeg: testavel na suite rapida.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from .common import *  # noqa: F401,F403

__all__ = ["DEFAULT_SHORTCUTS", "ShortcutsMixin", "normalize_keys"]

# Acao -> (rotulo, atalho padrao). Acoes de playback/edicao/exportacao do
# plano (itens 290-293 usam estas mesmas acoes).
DEFAULT_SHORTCUTS: Dict[str, Tuple[str, str]] = {
    "playback.play": ("Reproduzir/Pausar", "Space"),
    "playback.jkl_reverse": ("J - reverter", "J"),
    "playback.pause": ("K - pausar", "K"),
    "playback.jkl_forward": ("L - avancar", "L"),
    "playback.shuttle_reverse": ("Shuttle reverso", "Shift+J"),
    "playback.shuttle_forward": ("Shuttle avancado", "Shift+L"),
    "timeline.split": ("Dividir clipes no playhead", "Ctrl+K"),
    "timeline.split_selected": ("Dividir clipes selecionados", "S"),
    "timeline.delete": ("Excluir clipe", "Delete"),
    "timeline.ripple_delete": ("Ripple delete", "Shift+Delete"),
    "timeline.clear_selection": ("Limpar seleção", "Esc"),
    "timeline.copy": ("Copiar clipes", "Ctrl+C"),
    "timeline.paste": ("Colar clipes no playhead", "Ctrl+V"),
    "timeline.duplicate": ("Duplicar clipes", "Ctrl+D"),
    "timeline.group": ("Agrupar clipes", "Ctrl+G"),
    "timeline.ungroup": ("Desagrupar clipes", "Ctrl+Shift+G"),
    "timeline.join": ("Juntar trechos contíguos", "Ctrl+J"),
    "timeline.nudge_left": ("Mover clipes um quadro à esquerda", "Alt+Left"),
    "timeline.nudge_right": ("Mover clipes um quadro à direita", "Alt+Right"),
    "timeline.nudge_left_ten": ("Mover clipes dez quadros à esquerda", "Alt+Shift+Left"),
    "timeline.nudge_right_ten": ("Mover clipes dez quadros à direita", "Alt+Shift+Right"),
    # Existing toolbar operations; users can bind them without stealing a key.
    "timeline.toggle_ripple_trim": ("Ativar/desativar ripple trim", ""),
    "timeline.close_gap": ("Fechar vazio sob o playhead", ""),
    "timeline.nest": ("Aninhar clipes selecionados", ""),
    "timeline.flatten": ("Achatar sequência selecionada", ""),
    "timeline.add_text": ("Adicionar cartão de texto", ""),
    "timeline.toggle_snap": ("Ativar/desativar ímã", ""),
    "timeline.export_marker_csv": ("Exportar marcadores CSV", ""),
    "timeline.zoom_in": ("Aumentar zoom da timeline", ""),
    "timeline.zoom_out": ("Diminuir zoom da timeline", ""),
    "timeline.hand": ("Ferramenta Mão: navegar na timeline", "H"),
    # Item 323: sem atalho padrao de proposito -- nao toma uma combinacao do
    # usuario; a acao abre um dialogo que pede o delta em segundos da fonte.
    "timeline.slip": ("Slip: deslocar a fonte", ""),
    "timeline.roll": ("Roll: mover o corte", ""),
    "timeline.slide": ("Slide: deslizar o trecho", ""),
    "timeline.extend": ("Estender borda", ""),
    "timeline.rate_stretch": ("Ajustar duração e velocidade", ""),
    # Item 328: abre/fecha o monitor de trim no trecho selecionado.
    "timeline.trim_monitor": ("Monitor de trim", "T"),
    "timeline.marker": ("Adicionar marcador", "M"),
    "timeline.region_in": ("Marcar entrada da região", "I"),
    "timeline.region_out": ("Marcar saída da região", "O"),
    "playback.previous_frame": ("Quadro anterior", "Left"),
    "playback.next_frame": ("Próximo quadro", "Right"),
    "playback.previous_ten": ("Voltar dez quadros", "Shift+Left"),
    "playback.next_ten": ("Avançar dez quadros", "Shift+Right"),
    "playback.start": ("Ir ao início", "Home"),
    "playback.end": ("Ir ao fim", "End"),
    "edit.undo": ("Desfazer", "Ctrl+Z"),
    "edit.redo": ("Refazer", "Ctrl+Shift+Z"),
    "export.start": ("Exportar", "Ctrl+M"),
    "view.command_palette": ("Paleta de comandos", "Ctrl+Shift+P"),
    "view.shortcuts": ("Configurar atalhos", ""),
    "view.reset_layout": ("Restaurar tamanho dos painéis", ""),
    "view.layouts": ("Painéis e layouts", ""),
    "view.settings": ("Configurações", ""),
    "view.captions": ("Editar legendas", ""),
    "view.project_versions": ("Versões salvas do projeto", ""),
    "view.fullscreen": ("Tela cheia do Programa", "F11"),
    "view.clean_feed": ("Saída limpa do Programa", "Shift+F11"),
}

DEFAULT_SHORTCUTS.update({f"multicam.angle_{n}": (f"Multicam: câmera {n}", str(n)) for n in range(1,10)})

_MODIFICADORES = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "shift": "Shift",
    "alt": "Alt",
    "meta": "Meta",
    "cmd": "Meta",
    "win": "Meta",
    "super": "Meta",
}
_NAMED = {
    "space": "Space",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "delete": "Delete",
    "enter": "Enter",
    "return": "Enter",
    "esc": "Esc",
    "escape": "Esc",
    "tab": "Tab",
    "home": "Home",
    "end": "End",
    "backspace": "Backspace",
    "pageup": "PageUp",
    "pagedown": "PageDown",
}
_FUNCTION = re.compile(r"^f([1-9]|1[0-2])$")
_TECLA = re.compile(r"^[A-Za-z0-9]$")


def normalize_keys(raw: Any) -> str:
    """Canoniza a combinacao. Devolve "" se for invalida/vazia."""
    tokens = [t.strip() for t in str(raw or "").split("+")]
    if not tokens or any(not t for t in tokens):
        return ""
    mods: List[str] = []
    tecla = ""
    for token in tokens:
        baixo = token.lower()
        if baixo in _MODIFICADORES:
            nome = _MODIFICADORES[baixo]
            if nome not in mods:
                mods.append(nome)
            continue
        if tecla:
            return ""
        if baixo in _NAMED:
            tecla = _NAMED[baixo]
            continue
        if _FUNCTION.match(baixo):
            tecla = baixo.upper()
            continue
        if _TECLA.match(token):
            tecla = token.upper()
            continue
        return ""
    if not tecla:
        return ""
    # Ordem canonica dos modificadores (independente da digitacao).
    ordem = ["Ctrl", "Shift", "Alt", "Meta"]
    mods = [nome for nome in ordem if nome in mods]
    return "+".join(mods + [tecla])


class ShortcutsMixin:
    def _shortcuts_path(self) -> Path:
        return self.root / "shortcuts.json"

    def _load_overrides(self) -> Dict[str, str]:
        try:
            dados = _read_json(self._shortcuts_path())
        except EditorSuiteError:
            return {}
        if not isinstance(dados, dict):
            return {}
        return {
            str(k): normalize_keys(v)
            for k, v in dados.items()
            if str(k) in DEFAULT_SHORTCUTS and normalize_keys(v)
        }

    def list_shortcuts(self) -> Dict[str, Any]:
        """Item 290: mapa efetivo, marcando origem e conflitos."""
        overrides = self._load_overrides()
        acoes: List[Dict[str, Any]] = []
        usados: Dict[str, List[str]] = {}
        for action, (label, padrao) in DEFAULT_SHORTCUTS.items():
            atual = overrides.get(action, padrao)
            acoes.append(
                {
                    "action": action,
                    "label": label,
                    "shortcut": atual,
                    "default": padrao,
                    "custom": action in overrides,
                }
            )
            if atual:
                usados.setdefault(atual, []).append(action)
        conflitos = sorted(
            action
            for lista in usados.values()
            if len(lista) > 1
            for action in lista
        )
        return {
            "actions": acoes,
            "conflicts": conflitos,
            "customCount": len(overrides),
        }

    def set_shortcut(self, spec: ShortcutPatch) -> Dict[str, Any]:
        """Item 290: sobrepoe (ou limpa, com keys vazio) um atalho."""
        if spec.action not in DEFAULT_SHORTCUTS:
            raise EditorSuiteError(
                "SHORTCUT_UNKNOWN", "Acao desconhecida.", 422, spec.action
            )
        overrides = self._load_overrides()
        chave = normalize_keys(spec.keys)
        if str(spec.keys or "").strip() and not chave:
            raise EditorSuiteError("SHORTCUT_INVALID", "Combinação de teclas inválida.", 422)
        if chave:
            overrides[spec.action] = chave
        else:
            overrides.pop(spec.action, None)
        _atomic_json(self._shortcuts_path(), overrides)
        return self.list_shortcuts()

    def reset_shortcuts(self) -> Dict[str, Any]:
        caminho = self._shortcuts_path()
        caminho.unlink(missing_ok=True)
        return self.list_shortcuts()
