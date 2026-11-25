"""Presets (itens 45 e 82): uma pilha de efeitos -- ou um visual -- que vira nome.

O plano pede as duas coisas no mesmo lugar:

  item 45 -- "Qualquer Effect Stack pode virar: Preset. Inclusive compartilhavel."
  item 82 -- effect preset / animation preset / color preset / audio preset

Este modulo e PURO: monta, valida e aplica. Nao grava arquivo, nao toca no
FFmpeg. O formato de disco e o proprio documento que ele produz (`para_documento`),
para o preset que sai por "exportar" voltar por "importar" sem tradutor no meio.

Duas regras que valem a pena dizer em voz alta, porque sao a diferenca entre um
preset util e um preset que mente:

1. **Um preset nunca carrega algo que o render descartaria.** A pilha passa por
   `normalize_effects` ao nascer. Guardar `{"type": "pixelate"}` num preset e
   depois ver o render ignora-lo calado e o mesmo defeito que ja custou caro
   neste projeto.

2. **Importar um preset de fora AVISA o que nao entrou.** Um preset
   compartilhado pode citar um efeito que esta versao nao tem. O usuario tem de
   saber que aplicou 3 dos 5 efeitos -- nao descobrir olhando a tela.

Faixas: os numeros NAO sao copiados aqui. Saem de `GRADE_RANGES`,
`OVERLAY_RANGES` e do proprio modelo (`ClipPatch`), e ha teste amarrando os
tres. Duplicar faixa e a maneira mais rapida de ter duas verdades.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .common import ClipPatch, MAX_EFFECTS
from .audio_registry import MAX_AUDIO_EFFECTS
from .grade_graph import GRADE_FIELD_KEYS, GRADE_PRESETS, GRADE_PRESET_LABELS, GRADE_RANGES
from .overlay_graph import OVERLAY_ANIMATIONS, OVERLAY_RANGES
from .render_graph import clamp, normalize_effects, normalize_audio_effects
from .effect_stack import editable_effects, instantiate_effects, validate_effect_order

__all__ = [
    "CAMPOS_POR_TIPO",
    "FAIXAS",
    "MARCA",
    "MODOS",
    "PRESETS",
    "PRESET_KINDS",
    "PREFIXO_COR",
    "PRESET_VERSION",
    "Preset",
    "apply_preset",
    "faixa_do_modelo",
    "id_estavel",
    "kind_specs",
    "preset_from_json",
    "preset_from_stack",
    "preset_from_audio_stack",
    "preset_specs",
    "preset_to_json",
    "validate_preset",
]

PRESET_VERSION = 1
#: Chave que marca "isto e um preset nosso". Sem ela, importar um JSON
#: qualquer viraria um preset vazio em silencio.
MARCA = "pvsPreset"

PRESET_KINDS: Tuple[str, ...] = ("effect", "animation", "color", "audio")

#: Prefixo do id dos presets de cor. Existe porque esses presets SAO os da
#: camada de cor do projeto (`GRADE_PRESETS`) -- a interface usa o sufixo para
#: chamar a porta certa.
PREFIXO_COR = "cor_"

#: Como o preset se junta ao que ja existe.
MODOS: Tuple[str, ...] = ("substituir", "acrescentar")

CAMPOS_POR_TIPO: Dict[str, Tuple[str, ...]] = {
    "effect": ("effects",),
    "animation": (*OVERLAY_RANGES, "overlayAnimation"),
    "color": GRADE_FIELD_KEYS,
    "audio": ("volume", "audioEffects"),
}

#: Rotulos para a interface. A ordem e a que o navegador mostra.
ROTULOS_DE_TIPO: Dict[str, str] = {
    "effect": "Efeitos",
    "animation": "Animacao",
    "color": "Cor",
    "audio": "Audio",
}


def faixa_do_modelo(campo: str, modelo: Any = None) -> Tuple[float, float]:
    """A faixa de um campo lida do PROPRIO modelo.

    Ler em vez de repetir: se alguem mudar o limite no modelo, o preset passa
    a prender no limite novo sem ninguem lembrar de editar dois arquivos.

    Sao dois modelos: o clipe (`ClipPatch`) tem sobreposicao e volume; a cor
    do projeto vive em `GradePatch`. Passar o modelo errado levanta -- melhor
    que devolver uma faixa de outro campo.
    """
    fonte = ClipPatch if modelo is None else modelo
    info = fonte.model_fields.get(campo)
    if info is None:
        raise RuntimeError(f"campo {campo} nao existe em {fonte.__name__}")
    baixo: Optional[float] = None
    alto: Optional[float] = None
    for meta in info.metadata:
        # `is not None`, nunca `or`: `ge=0.0` e um limite de verdade e o zero
        # e falsy -- com `or` o limite de baixo sumia em todo campo que
        # comeca em zero.
        if getattr(meta, "ge", None) is not None:
            baixo = float(meta.ge)
        if getattr(meta, "le", None) is not None:
            alto = float(meta.le)
    if baixo is None or alto is None:
        raise RuntimeError(f"campo {campo} nao declara faixa em {fonte.__name__}")
    return baixo, alto


#: Faixa de cada campo por tipo. `effect` nao aparece: quem prende os
#: parametros dele e `effects_registry.normalize_effect_values`.
FAIXAS: Dict[str, Dict[str, Tuple[float, float]]] = {
    "animation": dict(OVERLAY_RANGES),
    "color": dict(GRADE_RANGES),
    "audio": {"volume": faixa_do_modelo("volume")},
}


@dataclass(frozen=True)
class Preset:
    """Um visual com nome.

    `campos` e o que o preset aplica, ja na forma do patch do clipe/projeto:
    `{"effects": [...]}` para efeito, os campos soltos para os outros tipos.
    """

    id: str
    label: str
    kind: str
    campos: Mapping[str, Any]
    #: `True` = vem de fabrica; `False` = o usuario salvou. E o que separa
    #: "Presets" de "Custom" no navegador de efeitos (item 76).
    builtin: bool = True
    descricao: str = ""

    @property
    def efeitos(self) -> Tuple[Dict[str, Any], ...]:
        """A pilha, so para o tipo `effect`."""
        return tuple(self.campos.get("effects") or ())

    def para_spec(self) -> Dict[str, Any]:
        """Forma serializavel para a interface (sem a funcao de build)."""
        ficha: Dict[str, Any] = {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "kindLabel": ROTULOS_DE_TIPO.get(self.kind, self.kind),
            "builtin": self.builtin,
            "descricao": self.descricao,
            "campos": dict(self.campos),
        }
        if self.kind == "color" and self.id.startswith(PREFIXO_COR):
            # O preset de cor daqui E um preset da camada de cor do projeto --
            # nao ha dois conjuntos. A interface precisa saber a que porta
            # bater, e derivar isso no QML cortando string seria fragil.
            ficha["gradePreset"] = self.id[len(PREFIXO_COR):]
        return ficha

    def para_documento(self) -> Dict[str, Any]:
        """O que vai para o disco e para o arquivo compartilhado."""
        return {
            MARCA: PRESET_VERSION,
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "descricao": self.descricao,
            "campos": dict(self.campos),
        }


def _preset(
    preset_id: str,
    label: str,
    kind: str,
    campos: Mapping[str, Any],
    *,
    descricao: str = "",
) -> Preset:
    return Preset(
        id=preset_id, label=label, kind=kind, campos=dict(campos),
        builtin=True, descricao=descricao,
    )


def _lista() -> List[Preset]:
    """Os presets de fabrica.

    Os de COR nao sao reescritos aqui: saem de `GRADE_PRESETS`, que ja existia
    e ja e o que o painel de cor mostra. Duas listas de looks de cor seria uma
    delas envelhecendo sozinha.
    """
    itens: List[Preset] = []

    # -- efeitos (item 45: qualquer pilha vira preset) --------------------
    itens.append(_preset(
        "pb_forte", "Preto e branco", "effect",
        {"effects": [{"type": "saturation", "value": 0.0}]},
        descricao="Tira toda a cor pelo ajuste de saturacao do clipe.",
    ))
    itens.append(_preset(
        "cinema_frio", "Cinema frio", "effect",
        {"effects": [{"type": "color_balance", "params": {"red": -0.08, "green": 0.0, "blue": 0.12}}]},
        descricao="Sombras para o azul, sem mexer no brilho.",
    ))
    itens.append(_preset(
        "super8", "Super 8", "effect",
        {"effects": [{"type": "film_grain", "params": {"strength": 22.0, "seed": 7.0}}]},
        descricao="Grao de filme com semente fixa: o mesmo resultado toda vez.",
    ))
    itens.append(_preset(
        "pixelizar", "Pixelizar forte", "effect",
        {"effects": [{"type": "pixelate", "params": {"size": 32.0}}]},
    ))
    itens.append(_preset(
        "sonho", "Sonho", "effect",
        {"effects": [
            {"type": "gaussian_blur", "params": {"sigma": 9.0}},
            {"type": "brightness", "value": 0.08},
        ]},
        descricao="Desfoque e um pouco de brilho. A ordem e a da pilha.",
    ))
    itens.append(_preset(
        "gravura", "Gravura", "effect",
        {"effects": [
            {"type": "posterize", "params": {"cores": 4.0}},
            {"type": "edge_detect", "params": {"mode": 2.0}},
        ]},
    ))

    # -- cor (fonte unica: GRADE_PRESETS) ---------------------------------
    for chave, valores in GRADE_PRESETS.items():
        itens.append(_preset(
            f"{PREFIXO_COR}{chave}",
            GRADE_PRESET_LABELS.get(chave, chave),
            "color",
            dict(valores),
            descricao="Look da camada de cor do projeto.",
        ))

    # -- animacao (movimento da sobreposicao) -----------------------------
    itens.append(_preset(
        "entrar_pela_esquerda", "Entrar pela esquerda", "animation",
        {"overlayX": 0.0, "overlayY": 0.5, "overlayAnimation": "slide"},
    ))
    itens.append(_preset(
        "canto_inferior_direito", "Canto inferior direito", "animation",
        {"overlayX": 1.0, "overlayY": 1.0, "overlayScale": 0.35},
    ))
    itens.append(_preset(
        "fantasma", "Fantasma", "animation",
        {"overlayOpacity": 0.35, "overlayAnimation": "fade"},
    ))
    itens.append(_preset(
        "picture_in_picture", "Picture in picture", "animation",
        {"overlayX": 0.72, "overlayY": 0.06, "overlayScale": 0.28, "overlayOpacity": 1.0},
    ))

    # -- audio (volume; EQ/compressor chegam com os itens 61-67) ----------
    itens.append(_preset("audio_silenciar", "Silenciar", "audio", {"volume": 0.0}))
    itens.append(_preset("audio_destaque", "Destaque", "audio", {"volume": 1.6}))
    itens.append(_preset("audio_fundo", "Fundo musical", "audio", {"volume": 0.35}))

    return itens


def id_estavel(texto: str) -> str:
    """Id derivado do nome, DETERMINISTICO.

    `hash()` de string nao serve: o Python embaralha o hash a cada processo
    (PYTHONHASHSEED), entao o mesmo preset ganharia um id diferente a cada
    arranque -- e o preset salvo pelo usuario nao seria mais encontrado.
    """
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:12]


def _verifica_ids_unicos(itens: Sequence[Preset]) -> None:
    """Id repetido some do dict SEM erro -- foi o que aconteceu no item 44."""
    ids = [item.id for item in itens]
    repetidos = sorted({chave for chave in ids if ids.count(chave) > 1})
    if repetidos:
        raise RuntimeError(f"id de preset declarado mais de uma vez -> {repetidos}")


def _verifica_tipos_conhecidos(itens: Sequence[Preset]) -> None:
    ruins = sorted({item.kind for item in itens if item.kind not in PRESET_KINDS})
    if ruins:
        raise RuntimeError(f"preset de fabrica com tipo desconhecido -> {ruins}")


DECLARADOS: Tuple[Preset, ...] = tuple(_lista())
_verifica_ids_unicos(DECLARADOS)
_verifica_tipos_conhecidos(DECLARADOS)

PRESETS: Dict[str, Preset] = {item.id: item for item in DECLARADOS}


# ---------------------------------------------------------------------------
# Da pilha do clipe para o preset (item 45)
# ---------------------------------------------------------------------------


def preset_from_stack(
    pilha: Any,
    *,
    label: str,
    kind: str = "effect",
    preset_id: Optional[str] = None,
    descricao: str = "",
) -> Preset:
    """Uma pilha de efeitos vira um preset.

    Levanta `ValueError` em vez de devolver um preset vazio: salvar uma pilha
    sem nada aproveitavel e um erro do usuario, e ele precisa saber -- nao
    receber um preset que nao faz nada.
    """
    if kind != "effect":
        raise ValueError(
            f"pilha de efeitos so vira preset de efeito, nao de {kind!r}"
        )
    limpa = normalize_effects(pilha)
    validate_effect_order(limpa)
    if not limpa:
        raise ValueError(
            "a pilha nao tem nenhum efeito aproveitavel: nada a salvar como preset"
        )
    if len(limpa) > MAX_EFFECTS:
        raise ValueError(f"a pilha passou de {MAX_EFFECTS} efeitos")
    texto = str(label or "").strip()
    if not texto:
        raise ValueError("o preset precisa de um nome")
    return Preset(
        id=str(preset_id or "").strip() or f"usuario_{id_estavel(texto)}",
        label=texto[:160],
        kind="effect",
        campos={"effects": limpa},
        builtin=False,
        descricao=str(descricao or "")[:300],
    )


def preset_from_audio_stack(pilha: Any, *, label: str, preset_id: Optional[str] = None) -> Preset:
    if not isinstance(pilha, (list, tuple)) or len(pilha) > MAX_AUDIO_EFFECTS:
        raise ValueError(f"A cadeia de áudio precisa respeitar o limite de {MAX_AUDIO_EFFECTS} efeitos.")
    effects = normalize_audio_effects(pilha)
    if not effects:
        raise ValueError("A cadeia não tem efeitos de áudio aproveitáveis para salvar.")
    name = str(label or "").strip()
    if not name:
        raise ValueError("O preset de áudio precisa de um nome.")
    return Preset(id=str(preset_id or "").strip() or f"usuario_audio_{id_estavel(name)}",
                  label=name[:160], kind="audio", campos={"audioEffects":effects}, builtin=False)


# ---------------------------------------------------------------------------
# Validacao: o que entra de fora (arquivo, colega, versao futura)
# ---------------------------------------------------------------------------


def _limpa_campos(
    kind: str, campos: Any
) -> Tuple[Dict[str, Any], List[str]]:
    """Prende cada campo na faixa e devolve (campos, avisos)."""
    avisos: List[str] = []
    if not isinstance(campos, Mapping):
        return {}, ["o preset nao tem campos legiveis"]
    permitidos = CAMPOS_POR_TIPO.get(kind, ())
    faixas = FAIXAS.get(kind, {})
    saida: Dict[str, Any] = {}
    for chave, valor in campos.items():
        nome = str(chave)
        if nome not in permitidos:
            avisos.append(f"campo desconhecido em preset de {kind}: {nome}")
            continue
        if nome == "overlayAnimation":
            if str(valor) not in OVERLAY_ANIMATIONS:
                avisos.append(
                    f"animacao desconhecida {valor!r}: "
                    f"vale {', '.join(OVERLAY_ANIMATIONS)}"
                )
                continue
            saida[nome] = str(valor)
            continue
        if nome == "audioEffects":
            original = valor if isinstance(valor, list) else []
            normalized = normalize_audio_effects(original)
            if len(normalized) != len(original):
                avisos.append("Efeitos de áudio desconhecidos ou acima do limite ficaram de fora.")
            saida[nome] = normalized
            continue
        if nome == "effects":
            original = valor if isinstance(valor, list) else []
            limpos = normalize_effects(original)
            if len(limpos) != len(original):
                perdas = [
                    str(item.get("type"))
                    for item in original
                    if isinstance(item, dict)
                ]
                avisos.append(
                    "efeitos que o render descartaria e ficaram de fora: "
                    + ", ".join(perdas)
                )
            saida[nome] = limpos
            continue
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            avisos.append(f"{nome}: {valor!r} nao e numero")
            continue
        if nome in faixas:
            baixo, alto = faixas[nome]
            preso = clamp(numero, baixo, alto)
            if preso != numero:
                avisos.append(
                    f"{nome}: {numero:g} ficou em {preso:g} (a faixa e {baixo:g}..{alto:g})"
                )
            numero = preso
        saida[nome] = round(numero, 4)
    return saida, avisos


def validate_preset(raw: Any) -> Dict[str, Any]:
    """`{'ok', 'preset', 'avisos', 'erros'}` -- nunca levanta.

    O preset que sai daqui e sempre aplicavel. Os `avisos` dizem o que foi
    perdido no caminho; os `erros` dizem por que nao ha preset.
    """
    if not isinstance(raw, Mapping):
        return {"ok": False, "preset": None, "avisos": [], "erros": ["o preset nao e um objeto"]}

    versao = raw.get(MARCA)
    if versao is None:
        return {
            "ok": False, "preset": None, "avisos": [],
            "erros": [f"nao parece um preset daqui: falta a marca {MARCA!r}"],
        }
    try:
        versao_num = int(versao)
    except (TypeError, ValueError):
        return {"ok": False, "preset": None, "avisos": [], "erros": [f"versao invalida: {versao!r}"]}
    if versao_num > PRESET_VERSION:
        return {
            "ok": False, "preset": None, "avisos": [],
            "erros": [
                f"o preset e da versao {versao_num} e esta versao le ate "
                f"{PRESET_VERSION}: atualize antes de importar"
            ],
        }

    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in PRESET_KINDS:
        return {
            "ok": False, "preset": None, "avisos": [],
            "erros": [f"tipo de preset desconhecido: {raw.get('kind')!r}"],
        }

    label = str(raw.get("label") or "").strip()
    if not label:
        return {"ok": False, "preset": None, "avisos": [], "erros": ["o preset nao tem nome"]}

    campos, avisos = _limpa_campos(kind, raw.get("campos"))
    if kind == "effect" and not campos.get("effects"):
        return {
            "ok": False, "preset": None, "avisos": avisos,
            "erros": ["o preset de efeito nao sobrou nenhum efeito aplicavel"],
        }
    if kind == "audio" and set(campos) == {"audioEffects"} and not campos["audioEffects"]:
        return {"ok": False, "preset": None, "avisos": avisos,
                "erros": ["O preset não tem efeitos de áudio aplicáveis."]}
    if kind != "effect" and not campos:
        return {
            "ok": False, "preset": None, "avisos": avisos,
            "erros": [f"o preset de {kind} nao tem nenhum campo aplicavel"],
        }

    if kind == "effect":
        try:
            validate_effect_order(campos["effects"])
        except ValueError as exc:
            return {"ok": False, "preset": None, "avisos": avisos, "erros": [str(exc)]}
    preset = Preset(
        id=str(raw.get("id") or "").strip()[:80] or f"importado_{id_estavel(label)}",
        label=label[:160],
        kind=kind,
        campos=campos,
        builtin=bool(raw.get("builtin", False)),
        descricao=str(raw.get("descricao") or "")[:300],
    )
    return {"ok": True, "preset": preset, "avisos": avisos, "erros": []}


def preset_from_json(texto: str) -> Dict[str, Any]:
    """Le o documento JSON. Mesma forma de `validate_preset`."""
    try:
        dados = json.loads(texto)
    except (TypeError, ValueError) as exc:
        return {
            "ok": False, "preset": None, "avisos": [],
            "erros": [f"o arquivo nao e JSON valido: {exc}"],
        }
    return validate_preset(dados)


def preset_to_json(preset: Preset) -> str:
    return json.dumps(preset.para_documento(), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Aplicar
# ---------------------------------------------------------------------------


def apply_preset(
    preset: Preset,
    *,
    atual: Any = None,
    modo: str = "substituir",
) -> Dict[str, Any]:
    """O patch de campos que aplica o preset. Levanta em uso impossivel.

    `atual` e o que ja esta no clipe/projeto -- so o modo `acrescentar` olha
    para ele. Devolver o patch (em vez de mexer no clipe) mantem este modulo
    puro e deixa a ponte decidir o que fazer com o resultado.
    """
    if modo not in MODOS:
        raise ValueError(f"modo desconhecido: {modo!r}; vale {', '.join(MODOS)}")
    if not isinstance(preset, Preset):
        raise ValueError("esperado um Preset")
    audio_stack = preset.kind == "audio" and "audioEffects" in preset.campos
    if preset.kind != "effect" and not audio_stack and modo == "acrescentar":
        raise ValueError(
            f"preset de {preset.kind} substitui, nao acrescenta: nao ha pilha para somar"
        )

    if audio_stack:
        patch = dict(preset.campos)
        new_effects = instantiate_effects(normalize_audio_effects(patch["audioEffects"]))
        if len(patch["audioEffects"]) > MAX_AUDIO_EFFECTS:
            raise ValueError(f"A cadeia excede o limite de {MAX_AUDIO_EFFECTS} efeitos de áudio.")
        existing = (editable_effects(normalize_audio_effects(atual.get("audioEffects")), "audio-existing")
                    if modo == "acrescentar" and isinstance(atual, Mapping) else [])
        if len(existing) + len(new_effects) > MAX_AUDIO_EFFECTS:
            raise ValueError(f"A cadeia excede o limite de {MAX_AUDIO_EFFECTS} efeitos de áudio.")
        patch["audioEffects"] = existing + new_effects
        return patch
    if preset.kind != "effect":
        patch = dict(preset.campos)
        if preset.kind == "color":
            # Aplicar um look e querer ve-lo: um preset de cor que chega com a
            # camada desligada nao muda nada na tela e parece defeito.
            patch["enabled"] = True
        return patch

    novos = instantiate_effects(preset.campos.get("effects"))
    validate_effect_order(novos)
    if modo == "substituir":
        return {"effects": novos}

    existentes = editable_effects(normalize_effects(
        atual.get("effects") if isinstance(atual, Mapping) else atual
    ), "preset-existing")
    if len(existentes) + len(novos) > MAX_EFFECTS:
        raise ValueError(
            f"a pilha ficaria com {len(existentes) + len(novos)} efeitos "
            f"(o limite e {MAX_EFFECTS})"
        )
    # Efeito estrutural muda a contagem de quadros: so pode ser o ultimo.
    combined = [*existentes, *novos]
    validate_effect_order(combined)
    return {"effects": combined}


# ---------------------------------------------------------------------------
# Para a interface
# ---------------------------------------------------------------------------


def kind_specs() -> List[Dict[str, Any]]:
    """`[{id, label, presetIds}]` -- LISTA, nunca dict.

    O irmao das categorias de efeito devolvia dict e a propriedade do QML era
    `QVariantList`: a conversao falhava calada e a interface recebia lista
    vazia. Lista desde o inicio.
    """
    return [
        {
            "id": kind,
            "label": ROTULOS_DE_TIPO[kind],
            "presetIds": [
                item.id for item in DECLARADOS if item.kind == kind
            ],
        }
        for kind in PRESET_KINDS
    ]


def preset_specs(itens: Optional[Sequence[Preset]] = None) -> List[Dict[str, Any]]:
    """Ficha de cada preset. Sem argumento, so os de fabrica."""
    fonte = DECLARADOS if itens is None else itens
    return [item.para_spec() for item in fonte]


def list_by_kind(itens: Optional[Sequence[Preset]] = None) -> Dict[str, List[str]]:
    """`{tipo: [ids]}` -- consulta em Python (nao atravessa para o QML)."""
    fonte = DECLARADOS if itens is None else itens
    return {
        kind: [item.id for item in fonte if item.kind == kind]
        for kind in PRESET_KINDS
    }
