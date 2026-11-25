"""SelectionModel — a selecao como ESTADO do editor, nao como CSS (secao 13).

Antes a selecao era uma string (`selectedClipId`) no controlador e uma borda
laranja no QML. Isso cobria um clipe e so: nao havia como selecionar dois,
nem como o desfazer saber o que estava selecionado. Aqui a selecao e um
conjunto ordenado, puro, com a operacao de retangulo resolvida fora do QML --
o QML so informa a area em pixels.

Puro: sem Qt, sem disco.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence, Tuple


def _num(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float(default)
    return result


class SelectionModel:
    """Conjunto de ids selecionados, com o "primario" sendo o ultimo entrado.

    A ordem importa: o Inspetor mostra o primario, e o desfazer precisa
    devolver a selecao de antes. Por isso e lista ordenada, e nao `set`.
    """

    __slots__ = ("_ids",)

    def __init__(self, ids: Iterable[str] = ()) -> None:
        self._ids: List[str] = []
        for clip_id in ids:
            self.add(clip_id)

    # -- leitura ------------------------------------------------------
    @property
    def ids(self) -> Tuple[str, ...]:
        return tuple(self._ids)

    @property
    def count(self) -> int:
        return len(self._ids)

    @property
    def is_empty(self) -> bool:
        return not self._ids

    @property
    def primary(self) -> str:
        """Ultimo selecionado -- o clipe que o Inspetor mostra."""
        return self._ids[-1] if self._ids else ""

    def contains(self, clip_id: Any) -> bool:
        return str(clip_id or "") in self._ids

    def as_list(self) -> List[str]:
        return list(self._ids)

    # -- escrita ------------------------------------------------------
    def clear(self) -> bool:
        """Devolve True se algo mudou (o QML so reage a mudanca real)."""
        if not self._ids:
            return False
        self._ids = []
        return True

    def set(self, ids: Iterable[str]) -> bool:
        wanted: List[str] = []
        for clip_id in ids:
            value = str(clip_id or "")
            if value and value not in wanted:
                wanted.append(value)
        if wanted == self._ids:
            return False
        self._ids = wanted
        return True

    def add(self, clip_id: Any) -> bool:
        value = str(clip_id or "")
        if not value or value in self._ids:
            return False
        self._ids.append(value)
        return True

    def remove(self, clip_id: Any) -> bool:
        value = str(clip_id or "")
        if value not in self._ids:
            return False
        self._ids.remove(value)
        return True

    def toggle(self, clip_id: Any) -> bool:
        """CTRL+clique: adiciona se faltava, tira se ja estava."""
        value = str(clip_id or "")
        if not value:
            return False
        return self.remove(value) if value in self._ids else self.add(value)

    def select_only(self, clip_id: Any) -> bool:
        value = str(clip_id or "")
        if not value:
            return self.clear()
        return self.set([value])

    def prune(self, existing: Iterable[str]) -> bool:
        """Descarta ids que nao existem mais (clipe excluido, desfazer...).

        Sem isto a selecao guardaria id morto e o painel ficaria mostrando
        um clipe que ja nao esta na timeline.
        """
        alive = {str(item or "") for item in existing}
        kept = [clip_id for clip_id in self._ids if clip_id in alive]
        if kept == self._ids:
            return False
        self._ids = kept
        return True

    # -- retangulo ----------------------------------------------------
    def select_in_rect(
        self,
        items: Sequence[Dict[str, Any]],
        rect: Sequence[float],
        *,
        additive: bool = False,
    ) -> bool:
        """Selecao por retangulo de arrasto.

        `items` sao caixas ja projetadas em pixels:
        `{"clipId": str, "x": float, "y": float, "w": float, "h": float}`.
        A projecao tempo->pixel nao acontece aqui: quem conhece o zoom e o
        `TimeMapper`, e duplicar a conta aqui seria a segunda fonte de erro.
        """
        if len(rect) != 4:
            return False
        left, top, right, bottom = (_num(value) for value in rect)
        if right < left:
            left, right = right, left
        if bottom < top:
            top, bottom = bottom, top
        inside: List[str] = []
        for item in items:
            clip_id = str(item.get("clipId") or "")
            if not clip_id:
                continue
            x = _num(item.get("x"))
            y = _num(item.get("y"))
            width = _num(item.get("w"))
            height = _num(item.get("h"))
            # Interseccao, nao contencao: o usuario espera pegar o clipe que
            # o retangulo TOCA, como em qualquer editor.
            if x + width < left or x > right or y + height < top or y > bottom:
                continue
            inside.append(clip_id)
        if additive:
            changed = False
            for clip_id in inside:
                changed = self.add(clip_id) or changed
            return changed
        return self.set(inside)
