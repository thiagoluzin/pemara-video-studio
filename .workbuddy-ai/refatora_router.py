"""Transformacao mecanica: aplica @guarded nos endpoints do editor.

Nao e codigo de producao: e um script de refatoracao usado uma vez.
Remove de cada endpoint o trio repetido (checagem de origem + try/except)
e passa a responsabilidade para o decorator `guarded`.
"""

import re
from pathlib import Path

alvo = Path("backend/editor_suite.py")
linhas = alvo.read_text(encoding="utf-8").splitlines()

saida = []
i = 0
removidos = 0
decoradores = 0

while i < len(linhas):
    linha = linhas[i]

    # 1) checagem de origem: 3 linhas sempre juntas
    if re.match(r"^\s*denied = protected\(request\)$", linha):
        if (
            i + 2 < len(linhas)
            and re.match(r"^\s*if denied:$", linhas[i + 1])
            and re.match(r"^\s*return denied$", linhas[i + 2])
        ):
            i += 3
            removidos += 1
            continue

    # 2) try: -> remove e dedenta o corpo ate o except
    if re.match(r"^\s*try:$", linha):
        # localiza o except correspondente no mesmo nivel
        profundidade = len(linha) - len(linha.lstrip())
        j = i + 1
        while j < len(linhas):
            atual = linhas[j]
            if not atual.strip():
                j += 1
                continue
            if (
                re.match(r"^\s*except EditorSuiteError as exc:$", atual)
                and (len(atual) - len(atual.lstrip())) == profundidade
            ):
                break
            j += 1
        corpo = linhas[i + 1 : j]
        # o corpo do try estava 4 espacos adentro
        for c in corpo:
            saida.append(c[4:] if c.startswith("    ") else c)
        # pula o bloco try/except inteiro
        i = j
        # except + return _error_response(exc)
        while i < len(linhas) and not re.match(
            r"^\s*return _error_response\(exc\)$", linhas[i]
        ):
            i += 1
        i += 1
        continue

    # 3) marca o decorator antes de cada endpoint
    if re.match(r"^\s*async def editor_", linha):
        saida.append("    @guarded")
        decoradores += 1

    saida.append(linha)
    i += 1

alvo.write_text("\n".join(saida) + "\n", encoding="utf-8")
print(f"checagens de origem removidas: {removidos}")
print(f"@guarded aplicados: {decoradores}")
