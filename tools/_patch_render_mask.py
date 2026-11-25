"""Patch temporario: liga chroma key e mascara ao grafo de render."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
q = RAIZ / "backend" / "editor_core" / "render_graph.py"
r = q.read_text(encoding="utf-8")

DE3 = (
    '        effect_chain = effects_filter(normalize_effects(spec.get("effects")))\n'
    "        if effect_chain:\n"
    "            pieces.append(effect_chain)\n"
)
PARA3 = DE3 + (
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
assert DE3 in r, "DE3"
r = r.replace(DE3, PARA3, 1)

DE4 = (
    '        pieces.append("format=yuv420p")\n'
    '        filters.append(f"[{input_index}:v]" + ",".join(pieces) + f"[{label}]")\n'
    "        labels.append(label)\n"
)
PARA4 = (
    '        pieces.append("format=yuv420p")\n'
    "        if tem_mascara:\n"
    "            # O ramo da mascara precisa do tamanho do quadro e de um\n"
    "            # rotulo proprio por clipe: dois clipes com mascara no mesmo\n"
    "            # grafo repetiriam `[mb]` e o FFmpeg recusaria tudo.\n"
    '            rotulo_mascara = f"{prefix}mk{index}"\n'
    '            pieces[-1] = "format=rgba"\n'
    "            filters.extend(\n"
    "                mask_alpha_filters(\n"
    "                    mascara,\n"
    "                    width,\n"
    "                    height,\n"
    "                    prefix=rotulo_mascara,\n"
    '                    out_label=f"[{rotulo_mascara}o]",\n'
    "                    duration=_duracao_com_vazio(spec, gaps, index),\n"
    "                )\n"
    "            )\n"
    "            filters.append(\n"
    '                f"[{input_index}:v]" + ",".join(pieces) + f"[{prefix}cx{index}]"\n'
    "            )\n"
    '            filters.append(f"[{prefix}cx{index}][{rotulo_mascara}o]alphamerge[{label}]")\n'
    "        else:\n"
    '            filters.append(f"[{input_index}:v]" + ",".join(pieces) + f"[{label}]")\n'
    "        labels.append(label)\n"
)
assert DE4 in r, "DE4"
r = r.replace(DE4, PARA4, 1)

DE5 = "from typing import Any, Dict, List, Optional, Sequence, Tuple\n"
assert DE5 in r, "DE5"
r = r.replace(
    DE5,
    DE5 + "\nfrom .mask_graph import chroma_key_filters, mask_alpha_filters\n",
    1,
)

DE6 = "def build_video_graph(\n"
assert DE6 in r, "DE6"
HELPERS = (
    "def _chroma_key_chain(raw: Any) -> List[str]:\n"
    '    """Filtros de chroma key SEM os rotulos de entrada/saida.\n'
    "\n"
    "    `chroma_key_filters` monta um grafo completo (com `[0]` e `[saida]`),\n"
    "    o que nao serve no meio de uma cadeia de clipe. Aqui a mesma\n"
    "    sequencia volta sem as pontas, para entrar no `pieces`.\n"
    '    """\n'
    '    montado = chroma_key_filters(raw, video_label="", out_label="")\n'
    "    limpos: List[str] = []\n"
    "    for item in montado:\n"
    "        corpo = item\n"
    '        if corpo.startswith("["):\n'
    '            corpo = corpo.split("]", 1)[1]\n'
    '        if corpo.endswith("]"):\n'
    '            corpo = corpo.rsplit("[", 1)[0]\n'
    "        limpos.append(corpo)\n"
    "    return limpos\n"
    "\n"
    "\n"
    "def _duracao_com_vazio(\n"
    "    spec: Dict[str, Any], gaps: Sequence[float], index: int\n"
    ") -> float:\n"
    '    """Duracao do clipe JA com o preto do vazio que vem depois.\n'
    "\n"
    "    A mascara tem fonte propria e precisa durar o que o clipe ocupa no\n"
    "    quadro final -- senao o `alphamerge` fica sem par no fim.\n"
    '    """\n'
    "    total = clip_output_duration(spec)\n"
    "    if index + 1 < len(gaps):\n"
    "        total += max(0.0, num(gaps[index + 1], 0.0))\n"
    "    return max(0.04, total)\n"
    "\n"
    "\n"
)
r = r.replace(DE6, HELPERS + DE6, 1)

q.write_text(r, encoding="utf-8")
print("render_graph patchado")
