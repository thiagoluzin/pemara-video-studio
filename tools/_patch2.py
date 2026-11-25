from pathlib import Path

q = Path("backend/editor_core/render_graph.py")
r = q.read_text(encoding="utf-8")

DE = (
    "        # Item 40: chroma key ANTES do reescalonamento (o conta-gotas do\n"
    "        # usuario escolhe a cor no pixel do quadro de ORIGEM).\n"
    '        chave = spec.get("chromaKey")\n'
    '        chave_ativa = isinstance(chave, dict) and chave.get("enabled", True)\n'
    "        if chave_ativa:\n"
    '            pieces.append("format=rgba")\n'
    "            pieces.extend(_chroma_key_chain(chave))\n"
    "        # Item 37: mascara. Vira um RAMO a parte (ela tem fonte propria) e\n"
    "        # o clipe e recortado com `alphamerge` no fim da cadeia.\n"
    '        mascara = spec.get("mask")\n'
    '        tem_mascara = isinstance(mascara, dict) and mascara.get("enabled", True)\n'
)
PARA = (
    "        # Item 40: chroma key. O alfa tem de nascer no FIM da cadeia -- o\n"
    "        # `format=yuv420p` que fecha o clipe apaga o alfa criado antes\n"
    "        # dele, e a chave sumia sem erro nenhum (medido: fundo com alfa\n"
    "        # 255 depois da chave).\n"
    '        chave = spec.get("chromaKey")\n'
    '        chave_ativa = isinstance(chave, dict) and chave.get("enabled", True)\n'
    "        # Item 37: mascara. Vira um RAMO a parte (ela tem fonte propria) e\n"
    "        # o clipe e recortado com `alphamerge` no fim da cadeia.\n"
    '        mascara = spec.get("mask")\n'
    '        tem_mascara = isinstance(mascara, dict) and mascara.get("enabled", True)\n'
)
assert DE in r, "DE"
r = r.replace(DE, PARA, 1)

DE2 = (
    '        pieces.append("format=yuv420p")\n'
    "        if tem_mascara:\n"
)
PARA2 = (
    '        pieces.append("format=yuv420p")\n'
    "        if chave_ativa:\n"
    '            pieces[-1] = "format=rgba"\n'
    "            pieces.extend(_chroma_key_chain(chave))\n"
    "        if tem_mascara:\n"
)
assert DE2 in r, "DE2"
r = r.replace(DE2, PARA2, 1)

# A mascara vence quando as duas estao ligadas: ela reescreve o alfa.
DE3 = "            rotulo_mascara = f\"{prefix}mk{index}\"\n"
PARA3 = (
    "            # Mascara + chroma key no mesmo clipe: o `alphamerge`\n"
    "            # REESCREVE o alfa, entao a mascara vence. E o que o usuario\n"
    "            # pede quando recorta depois de tirar o fundo.\n"
    + DE3
)
assert DE3 in r, "DE3"
r = r.replace(DE3, PARA3, 1)

q.write_text(r, encoding="utf-8")
print("patch 2 aplicado")
