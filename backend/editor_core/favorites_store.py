"""Favoritos do navegador de efeitos (itens 76 e 61).

O plano pede um separador "Favorites" no navegador, ao lado de Video Effects,
Audio Effects, Transitions, Presets e Custom. Uma aba de favoritos sem como
marcar favorito seria decoracao -- entao o armazenamento vem antes do painel.

E do USUARIO, como a biblioteca de presets: o mesmo efeito e favorito em todos
os projetos. Mora em `root/favorites.json`.

Quatro tipos, porque o navegador tem uma aba so para os quatro:
`effect`, `audioEffect`, `transition` e `preset`.

**O tipo e aceito em QUALQUER caixa.** A interface manda `audioEffect`
(camelCase, igual as chaves que ela ja usa em `browserLibrary`) e o
armazenamento guarda o nome canonico. Antes o filtro comparava em minusculas
contra uma lista em camelCase: `"audioeffect"` nao estava na lista, o tipo era
recusado como desconhecido e a estrela do efeito de audio nao marcava nada --
sem mensagem na tela.

**Id que nao existe mais nao some calado.** Um efeito pode sair do registro
numa atualizacao e um preset pode ser apagado; o favorito fica apontando para
o vazio. A biblioteca guarda o id assim mesmo e quem resolve e a interface --
que mostra a entrada apagada em vez de esconder. Um favorito que desaparece
sem explicacao e pior que um favorito riscado.

**Arquivo corrompido nao e apagado.** Vai para `favorites.json.corrompido` e
comeca limpo: o dado do usuario e preservado, e ele tem como recuperar.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .common import *  # noqa: F401,F403  (EditorSuiteError, _atomic_json, _read_json)

__all__ = ["FAVORITOS_VALIDOS", "FavoritesMixin", "tipo_canonico"]

#: Os quatro tipos que o navegador lista. A ordem e a da aba.
FAVORITOS_VALIDOS = ("effect", "audioEffect", "transition", "preset")

#: `{"audioeffect": "audioEffect", ...}` -- a chave e a forma normalizada.
_CANONICOS = {nome.lower(): nome for nome in FAVORITOS_VALIDOS}

SUFIXO_CORROMPIDO = ".corrompido"


def tipo_canonico(kind: Any) -> Optional[str]:
    """O nome canonico do tipo, aceitando qualquer caixa. `None` se invalido."""
    return _CANONICOS.get(str(kind or "").strip().lower())


class FavoritesMixin:
    @property
    def favorites_path(self) -> Path:
        return self.root / "favorites.json"

    def _vazios(self) -> Dict[str, List[str]]:
        return {tipo: [] for tipo in FAVORITOS_VALIDOS}

    def _load_favorites(self) -> Dict[str, List[str]]:
        """Sempre devolve todos os tipos, com listas de strings unicas.

        Le tambem as chaves em caixa diferente: um arquivo gravado antes da
        canonicalizacao (ou editado a mao) nao pode perder o favorito.
        """
        caminho = self.favorites_path
        if not caminho.exists():
            return self._vazios()
        try:
            dados = _read_json(caminho)
        except EditorSuiteError:
            # Nao apagar o dado do usuario: separa e comeca limpo.
            try:
                caminho.replace(caminho.with_name(caminho.name + SUFIXO_CORROMPIDO))
            except OSError:
                pass
            return self._vazios()
        saida = self._vazios()
        for chave, bruto in (dados or {}).items():
            # Aceita a chave em qualquer caixa: um arquivo gravado antes da
            # canonicalizacao nao pode perder o favorito.
            tipo = tipo_canonico(chave)
            if tipo is None or not isinstance(bruto, list):
                continue
            vistos = saida[tipo]
            for item in bruto:
                texto = str(item or "").strip()
                if texto and texto not in vistos:
                    vistos.append(texto)
        return saida

    def _save_favorites(self, dados: Dict[str, List[str]]) -> None:
        with self.lock:
            _atomic_json(self.favorites_path, dados)

    def list_favorites(self) -> Dict[str, List[str]]:
        return self._load_favorites()

    def is_favorite(self, kind: str, item_id: str) -> bool:
        tipo = tipo_canonico(kind)
        if tipo is None:
            return False
        return str(item_id or "") in self._load_favorites()[tipo]

    def toggle_favorite(self, kind: str, item_id: str) -> Dict[str, Any]:
        """Marca ou desmarca. Devolve o estado NOVO e a lista do tipo."""
        tipo = tipo_canonico(kind)
        if tipo is None:
            raise EditorSuiteError(
                "INVALID_KIND",
                f"Tipo de favorito desconhecido: {kind!r}; vale {', '.join(FAVORITOS_VALIDOS)}.",
                400,
            )
        alvo = str(item_id or "").strip()
        if not alvo:
            raise EditorSuiteError("INVALID_ID", "Favorito sem identificacao.", 400)
        dados = self._load_favorites()
        if alvo in dados[tipo]:
            dados[tipo].remove(alvo)
            favorito = False
        else:
            dados[tipo].append(alvo)
            favorito = True
        self._save_favorites(dados)
        return {"kind": tipo, "id": alvo, "favorito": favorito, "ids": list(dados[tipo])}
