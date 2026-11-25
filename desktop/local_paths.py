"""Conversao de valores vindos do QML em caminhos locais do sistema.

ARMADILHA (PySide6) — o motivo deste modulo existir:

    `str(QUrl)` NAO devolve a URL.

O PyQt define `QUrl.__str__`; o PySide6 **nao**. A conversao cai no
`__repr__` e o resultado e literalmente::

    "PySide6.QtCore.QUrl('file:///D:/Videos/clipe final.mp4')"

Isso nao e um caminho: `Path(...).is_file()` devolve `False` e o import
morre com "Arquivo nao encontrado no disco." mesmo com o arquivo no lugar.
Em Qt 6.11 / PySide6 6.11.2, confirmado com sonda.

O QML entrega objetos `QUrl` sempre que o valor atravessa um tipo `url`:

    FileDialog.selectedFiles   -> list<url>   (MediaBin.qml)
    DropArea.drop.urls         -> list<url>   (arrastar do Explorer)

Os testes nao pegaram isso porque passavam `str(caminho)` e
`Path.as_uri()` — strings — enquanto a interface passa `QUrl`.

Regra: **todo slot que recebe caminho do QML passa por `local_path()`.**
"""

from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import QUrl

__all__ = ["local_path"]


def _from_text(text: str) -> str:
    """Caminho a partir de uma string (pode ser URL `file:` ou caminho cru)."""
    texto = text.strip()
    if not texto:
        return ""
    url = QUrl(texto)
    # `toLocalFile()` ja decodifica percent-encoding ("Meus%20V%C3%ADdeos"
    # -> "Meus Vídeos") e resolve UNC. E o caminho preferido.
    if url.isValid() and url.isLocalFile():
        local = url.toLocalFile()
        if local:
            return local
    if texto.lower().startswith("file:"):
        local = QUrl(texto).toLocalFile()
        if local:
            return local
        # `QUrl` recusou a URL (barra a menos, caracteres crus). Tirar o
        # esquema na mao: `file:///D:/x` -> `///D:/x` -> `D:/x`. O `lstrip`
        # e obrigatorio — sem ele sobra `/D:/x` e o Windows nao acha.
        resto = texto[len("file:") :].lstrip("/")
        if resto:
            return resto
    # Caminho cru do Windows ("D:\\x\\y.mp4") ou POSIX: devolve como veio.
    return texto


def local_path(value: Any) -> str:
    """Caminho local a partir de `QUrl`, `Path`, `str` ou `None`.

    Aceita as tres formas porque a origem varia: o QML manda `QUrl`, o
    nucleo manda `Path`, os testes mandam `str`.
    """
    if value is None:
        return ""
    # QUrl primeiro e SEMPRE: e o caso que o QML manda, e o unico em que
    # `str()` daria lixo.
    if isinstance(value, QUrl):
        if value.isEmpty():
            return ""
        local = value.toLocalFile()
        if local:
            return local
        # `Qt.url("D:/x")` nasce com esquema "d", nao "file": `toLocalFile()`
        # devolve vazio. A forma textual resolve pelo ramo de string.
        return _from_text(value.toString())
    if isinstance(value, os.PathLike):
        return str(value)
    return _from_text(str(value))
