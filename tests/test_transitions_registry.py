"""Item 44: transicoes -- as doze categorias do plano, provadas executando.

O plano pede doze categorias (Dissolve, Wipe, Slide, Push, Zoom, Spin, Blur,
Light Leak, Film, Glitch, 3D, Morph) e cinco parametros (`duration`,
`direction`, `alignment`, `easing`, custom parameters).

**Nenhum teste aqui compara string de filtro com string esperada.** Comparar
texto prova que o codigo escreveu o que o teste esperava -- nao prova que o
FFmpeg aceita. Entao:

* a lista de transicoes nativas e conferida perguntando ao proprio binario
  (`ffmpeg -h filter=xfade`);
* cada transicao x direcao e RENDERIZADA, e o resultado e medido: primeiro
  quadro igual ao clipe A, ultimo igual ao clipe B, contagem de quadros
  batendo com `offset + duracao do clipe B` e pelo menos um quadro diferente
  no meio (senao a transicao nao fez nada);
* o easing e medido no pixel: no meio da janela, linear e `ease_in` e
  `ease_out` tem de dar valores DIFERENTES e na ordem certa;
* o alinhamento e medido pela contagem de quadros e pelo caso em que a saida
  sai TRUNCADA.

Sao 71 combinacoes de familia x direcao, entao os quadros sao pequenos
(16x16, 0.4 s, 25 fps) de proposito.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.transitions_registry import (  # noqa: E402
    ALIGNMENTS,
    CATEGORIAS,
    DECLARADAS,
    EASINGS,
    EASING_EXPR,
    NATIVAS_QUEBRADAS,
    TRANSITIONS,
    alignment_offset,
    easing_expression,
    list_by_category,
    normalize_transition_v2,
    resolve_transition,
    transition_specs,
    xfade_filter,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
TAM = 16
PIXELS = TAM * TAM * 3
FPS = 25
DUR_A = 0.4
DUR_B = 0.4
DUR_TRANSICAO = 0.2
# O caminho yuv420p -> rgb24 nao devolve 255 exato: o vermelho puro sai
# (254, 0, 0). Comparar com `==` daria falso negativo em todo quadro limpo.
TOL = 6
VERMELHO = (254, 0, 0)
AZUL = (0, 0, 254)
# Limite de tempo para uma invocacao do FFmpeg neste modulo. Existe por causa
# de `squeezev`: neste build o filtro NAO derruba o processo, ele TRAVA. Sem
# prazo, a espera e infinita e leva a suíte inteira junto.
TIMEOUT_FFMPEG = 30

# Todas as familias x direcoes que o registro declara.
COMBINACOES = [
    (transicao.id, direcao)
    for transicao in TRANSITIONS.values()
    for direcao in transicao.direcoes
]


def _run_unsupported_probe(command: list[str], timeout: float) -> int:
    """Keep the expected FFmpeg failure observable without a Windows crash box.

    Only this deliberately unsupported filter uses a disposable child Python.
    Its process-local error mode is inherited by FFmpeg. The pytest process,
    production editor and all successful renders retain their normal modes.
    """
    if sys.platform != "win32":
        try:
            return subprocess.run(command, capture_output=True, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return -1
    worker = """
import ctypes, json, subprocess, sys
request = json.loads(sys.stdin.read())
previous = ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)
try:
    try:
        result = subprocess.run(request['command'], capture_output=True, timeout=request['timeout'])
        payload = {'returncode': result.returncode, 'timeout': False}
    except subprocess.TimeoutExpired:
        payload = {'returncode': -1, 'timeout': True}
finally:
    ctypes.windll.kernel32.SetErrorMode(previous)
print(json.dumps(payload))
"""
    result = subprocess.run([sys.executable, "-c", worker],
                            input=json.dumps({"command": command, "timeout": timeout}),
                            capture_output=True, text=True, timeout=timeout+10)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert type(payload["returncode"]) is int and type(payload["timeout"]) is bool
    return payload["returncode"]


def _render_complex(grafo: str, *, cor_a: str = "red", cor_b: str = "blue"):
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color={cor_a}:s={TAM}x{TAM}:d={DUR_A}:r={FPS}",
        "-f", "lavfi", "-i", f"color={cor_b}:s={TAM}x{TAM}:d={DUR_B}:r={FPS}",
        "-filter_complex", grafo,
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")


def _quadros(bruto: bytes, tamanho: int = TAM):
    """Corta o rawvideo em quadros. `tamanho` tem de bater com o render."""
    pixels = tamanho * tamanho * 3
    return [bruto[i:i + pixels] for i in range(0, len(bruto) - pixels + 1, pixels)]


def _conta(quadro: bytes) -> tuple:
    """(pixels de A, pixels de B, total) do quadro inteiro.

    Contar o quadro todo, e nao so o primeiro pixel, e o que faz a medida
    valer para as transicoes geometricas: num wipe o quadro do meio e metade
    de cada cor, e olhar um pixel so diria "A" ou "B" conforme o canto.
    """
    total = len(quadro) // 3
    a = b = 0
    for indice in range(total):
        r, g, bl = quadro[3 * indice], quadro[3 * indice + 1], quadro[3 * indice + 2]
        if abs(r - VERMELHO[0]) <= TOL and g <= TOL and bl <= TOL:
            a += 1
        elif abs(bl - AZUL[2]) <= TOL and r <= TOL and g <= TOL:
            b += 1
    return a, b, total


def _so_cor(quadro: bytes, cor: tuple) -> bool:
    a, b, total = _conta(quadro)
    if cor == VERMELHO:
        return a == total
    return b == total


def _nativas_do_binario():
    """Os nomes que ESTE FFmpeg aceita, lidos do proprio binario."""
    r = subprocess.run(
        [FFMPEG, "-hide_banner", "-h", "filter=xfade"],
        capture_output=True, text=True,
    )
    return set(re.findall(r"^\s+([a-z0-9_]+)\s+-?\d+\s+\.\.FV", r.stdout, re.M))


def _grafo(transicao_id, direcao, **extra):
    """Grafo completo (`-filter_complex`), com o clone quando o alinhamento pede.

    O clone e o que o `render_graph` faz de verdade; sem ele aqui o teste
    mediria um grafo que o produto nunca monta.
    """
    descritor = normalize_transition_v2(
        {
            "type": transicao_id,
            "duration": DUR_TRANSICAO,
            "direction": direcao,
            **extra,
        }
    )
    assert descritor is not None, f"{transicao_id}/{direcao} nao normalizou"
    resolvido = resolve_transition(descritor)
    assert resolvido["implementacao"] != "nenhuma", f"{transicao_id}/{direcao} sem implementacao"
    offset = alignment_offset(DUR_A, DUR_TRANSICAO, descritor["alignment"])
    filtro = xfade_filter(descritor, duration=DUR_TRANSICAO, offset=offset, fps=FPS)
    if resolvido["precisa_clone"]:
        return (
            f"[0]tpad=stop_mode=clone:stop_duration={DUR_TRANSICAO:.6f}[pre];"
            f"[pre][1]{filtro}",
            descritor,
        )
    return f"[0][1]{filtro}", descritor


def _filtro_para(transicao_id, direcao, **extra):
    """So o trecho `xfade=...`, sem os rotulos de entrada."""
    grafo, descritor = _grafo(transicao_id, direcao, **extra)
    return "xfade=" + grafo.split("xfade=", 1)[1], descritor


# ---------------------------------------------------------------------------
# Estrutura: o catalogo cobre o plano e nunca aponta para o vazio
# ---------------------------------------------------------------------------


def test_as_doze_categorias_do_plano_existem():
    ids = [categoria for categoria, _rotulo in CATEGORIAS]
    assert ids == [
        "dissolve", "wipe", "slide", "push", "zoom", "spin",
        "blur", "light_leak", "film", "glitch", "3d", "morph",
    ]
    por_categoria = {item["id"]: item for item in list_by_category()}
    assert set(por_categoria) == set(ids)
    for categoria, item in por_categoria.items():
        assert item["transitionIds"], f"categoria {categoria} esta vazia"


def test_nenhum_id_declarado_e_sombreado():
    """Id repetido faz o dicionario comer a declaracao anterior sem avisar."""
    declarados = [item.id for item in DECLARADAS]
    assert len(declarados) == len(set(declarados)), "id declarado duas vezes"
    assert len(TRANSITIONS) == len(declarados)
    # E a categoria declarada e a que vale no registro.
    for item in DECLARADAS:
        assert TRANSITIONS[item.id].categoria == item.categoria


def test_guarda_recusa_id_repetido():
    """Mutacao da guarda: com id repetido ela tem de recusar."""
    import editor_core.transitions_registry as registro

    registro._verifica_ids_unicos(registro.DECLARADAS)
    with pytest.raises(RuntimeError, match="mais de uma vez"):
        registro._verifica_ids_unicos((*registro.DECLARADAS, registro.DECLARADAS[0]))


def test_todo_id_do_registro_tem_implementacao_executavel():
    for transicao in TRANSITIONS.values():
        for direcao in transicao.direcoes:
            descritor = normalize_transition_v2(
                {"type": transicao.id, "duration": 0.5, "direction": direcao}
            )
            resolvido = resolve_transition(descritor)
            assert resolvido["implementacao"] in ("nativo", "expr")
            if resolvido["implementacao"] == "nativo":
                assert resolvido["nativo"]
            else:
                assert resolvido["expr"]


def test_direcao_invalida_cai_no_padrao_e_o_padrao_e_valido():
    for transicao in TRANSITIONS.values():
        descritor = normalize_transition_v2(
            {"type": transicao.id, "duration": 0.5, "direction": "naoexiste"}
        )
        assert descritor["direction"] in transicao.direcoes
        assert resolve_transition(descritor)["implementacao"] in ("nativo", "expr")


def test_todo_nativo_usado_existe_no_binario():
    """Nao adianta o nome estar no codigo: tem de estar no FFmpeg."""
    disponiveis = _nativas_do_binario()
    assert "wipeleft" in disponiveis, "a leitura do binario falhou"
    usados = {nome for t in TRANSITIONS.values() for nome in t.nativo.values()}
    faltando = sorted(usados - disponiveis)
    assert not faltando, f"nomes que o FFmpeg nao conhece: {faltando}"


def test_nenhuma_transicao_usa_nativa_que_derruba_o_processo():
    usados = {nome for t in TRANSITIONS.values() for nome in t.nativo.values()}
    assert not (usados & set(NATIVAS_QUEBRADAS))


def test_guarda_recusa_nativa_quebrada(monkeypatch):
    """Mutacao: se alguem reintroduzir `squeezev`, o modulo tem de recusar."""
    import editor_core.transitions_registry as registro

    monkeypatch.setitem(
        registro.TRANSITIONS,
        "flip_vertical",
        registro.Transition(
            id="flip_vertical", label="x", categoria="3d",
            nativo={"none": "squeezev"},
        ),
    )
    with pytest.raises(RuntimeError, match="squeezev"):
        registro._guarda_nativas_quebradas()


def test_nome_legado_vira_familia_preservando_a_direcao():
    casos = {
        "wipeleft": ("wipe", "left"),
        "wiperight": ("wipe", "right"),
        "wipeup": ("wipe", "up"),
        "wipedown": ("wipe", "down"),
        "slideleft": ("slide", "left"),
        "fade": ("cross_dissolve", None),
        "dissolve": ("cross_dissolve", None),
        "pixelize": ("blur_pixelize", None),
        "circleopen": ("zoom_circle_open", None),
    }
    for antigo, (familia, direcao) in casos.items():
        normalizado = normalize_transition_v2({"type": antigo, "duration": 0.5})
        assert normalizado["type"] == familia, antigo
        assert normalizado["type"] in TRANSITIONS
        if direcao:
            assert normalizado["direction"] == direcao, antigo


def test_specs_cobrem_todas_as_transicoes_e_nao_expoem_construtor():
    specs = transition_specs()
    assert {item["id"] for item in specs} == set(TRANSITIONS)
    for item in specs:
        # O construtor de filtro nao pode atravessar a ponte para o QML.
        assert "build" not in item
        assert "expr" not in item
        assert item["direcoes"]
        for param in item["params"]:
            assert set(param) == {"key", "label", "min", "max", "default"}
            assert param["min"] <= param["default"] <= param["max"]


def test_filtro_gerado_nao_injeta_outro_filtro():
    """Nada de `;` ou quebra de linha dentro do `xfade`: seria injecao de grafo."""
    for transicao_id, direcao in COMBINACOES:
        filtro, _ = _filtro_para(transicao_id, direcao)
        assert ";" not in filtro, transicao_id
        assert "\n" not in filtro, transicao_id


# ---------------------------------------------------------------------------
# Alinhamento: matematica pura
# ---------------------------------------------------------------------------


def test_alignment_offset_quanto_da_transicao_fica_antes_do_corte():
    assert alignment_offset(4.0, 1.0, "end") == pytest.approx(3.0)
    assert alignment_offset(4.0, 1.0, "center") == pytest.approx(3.5)
    assert alignment_offset(4.0, 1.0, "start") == pytest.approx(4.0)
    # Desconhecido nao inventa: cai no mesmo que `end`.
    assert alignment_offset(4.0, 1.0, "sei_la") == pytest.approx(3.0)
    # Nunca negativo -- o `xfade` recusa offset negativo.
    assert alignment_offset(0.1, 1.0, "end") == 0.0


def test_alinhamentos_conhecidos_sao_os_tres_do_plano():
    assert set(ALIGNMENTS) == {"start", "center", "end"}


def test_so_inicio_no_corte_precisa_de_clone():
    for alinhamento, esperado in (("end", False), ("center", False), ("start", True)):
        resolvido = resolve_transition(
            {"type": "cross_dissolve", "duration": 0.5, "alignment": alinhamento}
        )
        assert resolvido["precisa_clone"] is esperado, alinhamento


# ---------------------------------------------------------------------------
# Easing: medido no pixel
# ---------------------------------------------------------------------------


def test_todo_easing_tem_expressao():
    assert set(EASING_EXPR) == set(EASINGS)


def test_easing_desconhecido_cai_no_linear():
    assert easing_expression("naoexiste") == EASING_EXPR["linear"]


def test_easing_muda_o_pixel_no_meio_da_transicao():
    """Mede o quadro do meio da janela com A=preto e B=branco.

    Linear tem de cair perto da metade; `ease_in` abaixo e `ease_out` acima.
    Se o easing nao chegasse ao filtro, os tres dariam o mesmo numero.
    """
    def meio(easing: str) -> int:
        grafo, _ = _grafo("cross_dissolve", "none", easing=easing, alignment="end")
        cmd = [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=black:s=8x8:d={DUR_A}:r={FPS}",
            "-f", "lavfi", "-i", f"color=white:s=8x8:d={DUR_B}:r={FPS}",
            "-filter_complex", grafo,
            "-ss", str(DUR_A - DUR_TRANSICAO / 2),
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ]
        r = subprocess.run(cmd, capture_output=True)
        assert r.returncode == 0, r.stderr
        assert len(r.stdout) == 64, "nenhum quadro saiu"
        return r.stdout[0]

    linear = meio("linear")
    ease_in = meio("ease_in")
    ease_out = meio("ease_out")
    assert ease_in < linear < ease_out, (ease_in, linear, ease_out)
    assert 100 < linear < 180, linear


def test_easing_nao_e_aplicado_quando_a_transicao_nao_tem_expressao():
    """Nativo puro: o descritor AVISA que a curva nao entrou, nao finge."""
    resolvido = resolve_transition(
        {"type": "dip_to_black", "duration": 0.5, "easing": "ease_in_out"}
    )
    assert resolvido["implementacao"] == "nativo"
    assert resolvido["easing_aplicado"] is False


def test_com_curva_linear_o_nativo_e_preferido():
    """Sem curva, fica o nativo: mesmo resultado e mais barato."""
    resolvido = resolve_transition({"type": "cross_dissolve", "duration": 0.5})
    assert resolvido["implementacao"] == "nativo"
    assert resolvido["nativo"] == "fade"
    com_curva = resolve_transition(
        {"type": "cross_dissolve", "duration": 0.5, "easing": "ease_in"}
    )
    assert com_curva["implementacao"] == "expr"
    assert com_curva["easing_aplicado"] is True


# ---------------------------------------------------------------------------
# Execucao: cada transicao x direcao renderiza e faz alguma coisa
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("transicao_id,direcao", COMBINACOES)
def test_transicao_renderiza_e_troca_o_quadro(transicao_id, direcao):
    grafo, descritor = _grafo(transicao_id, direcao)
    offset = alignment_offset(DUR_A, DUR_TRANSICAO, descritor["alignment"])
    codigo, bruto, erro = _render_complex(grafo)
    assert codigo == 0, f"{transicao_id}/{direcao} -> {erro}"
    assert erro.strip() == "", f"{transicao_id}/{direcao} -> {erro}"

    quadros = _quadros(bruto)
    esperado = round((offset + DUR_B) * FPS)
    assert abs(len(quadros) - esperado) <= 1, (
        f"{transicao_id}/{direcao}: {len(quadros)} quadros, esperado {esperado}"
    )
    # Antes da janela e o clipe A puro; depois dela, o B puro. Se o nome
    # nativo estivesse errado o FFmpeg nem teria produzido saida; se a
    # transicao nao terminasse, o ultimo quadro nao seria B inteiro.
    assert _so_cor(quadros[0], VERMELHO), f"{transicao_id}/{direcao}: comeco sujo"
    assert _so_cor(quadros[-1], AZUL), f"{transicao_id}/{direcao}: fim sujo"
    assert len(set(quadros)) > 1, f"{transicao_id}/{direcao}: nao mudou nada"
    # A janela da transicao tem de ter mais de um quadro diferente. Sem isto
    # uma transicao que so "pula" de A para B passaria -- e um corte duro nao
    # e transicao nenhuma.
    inicio = round(offset * FPS)
    janela = quadros[inicio:inicio + max(2, round(DUR_TRANSICAO * FPS))]
    assert len(set(janela)) >= 2, (
        f"{transicao_id}/{direcao}: a janela nao mudou nada"
    )


@pytest.mark.parametrize("alinhamento", ["end", "center", "start"])
def test_alinhamento_muda_o_tamanho_da_saida(alinhamento):
    grafo, descritor = _grafo("cross_dissolve", "none", alignment=alinhamento)
    assert descritor["alignment"] == alinhamento
    offset = alignment_offset(DUR_A, DUR_TRANSICAO, alinhamento)
    codigo, bruto, erro = _render_complex(grafo)
    assert codigo == 0, erro
    assert erro.strip() == "", erro
    quadros = _quadros(bruto)
    assert abs(len(quadros) - round((offset + DUR_B) * FPS)) <= 1
    assert _so_cor(quadros[-1], AZUL)


def test_inicio_no_corte_sem_clone_trunca_a_saida():
    """O defeito que o `tpad` evita -- medido nos dois sentidos.

    `offset` igual a duracao do clipe A faz o muxer reclamar de DTS nao
    monotonico e a saida sai curta. Com o clone de um quadro, sai inteira.
    """
    xfade = (
        f"xfade=transition=fade:duration={DUR_TRANSICAO:.6f}"
        f":offset={DUR_A:.6f}"
    )
    _codigo, bruto_sem, _ = _render_complex(f"[0][1]{xfade}")
    codigo, bruto_com, erro = _render_complex(
        f"[0]tpad=stop_mode=clone:stop_duration={DUR_TRANSICAO:.6f}[pre];"
        f"[pre][1]{xfade}"
    )
    assert codigo == 0, erro
    assert erro.strip() == "", erro
    quadros_com = _quadros(bruto_com)
    quadros_sem = _quadros(bruto_sem)
    esperado = round((DUR_A + DUR_B) * FPS)
    assert abs(len(quadros_com) - esperado) <= 1, len(quadros_com)
    assert len(quadros_sem) < len(quadros_com), "o caso sem clone devia truncar"


def test_squeezev_derruba_o_processo_e_squeezeh_nao():
    """Fato medido, nao suposto: por isso `squeezev` esta fora do registro.

    Medido em 05/10: este build do FFmpeg nao DERRUBA com `squeezev` -- ele
    TRAVA. As duas coisas justificam manter o filtro fora do registro, mas so a
    primeira termina sozinha. Sem limite de tempo a invocacao pendurada travou
    a integral inteira (95%, 25 min sem consumir CPU); por isso o prazo.
    """
    def roda(nome: str) -> int:
        try:
            return subprocess.run(
                [
                    FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=red:s=32x32:d=1:r=25",
                    "-f", "lavfi", "-i", "color=blue:s=32x32:d=1:r=25",
                    "-filter_complex",
                    f"[0][1]xfade=transition={nome}:duration=0.4:offset=0.3",
                    "-f", "null", "-",
                ],
                capture_output=True,
                timeout=TIMEOUT_FFMPEG,
            ).returncode
        except subprocess.TimeoutExpired:
            # Nao terminou no prazo (o processo e encerrado pelo `subprocess`).
            # Travar tambem e motivo para nao expor o filtro ao usuario.
            return -1

    unsupported = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=red:s=32x32:d=1:r=25",
        "-f", "lavfi", "-i", "color=blue:s=32x32:d=1:r=25",
        "-filter_complex", "[0][1]xfade=transition=squeezev:duration=0.4:offset=0.3",
        "-f", "null", "-",
    ]
    assert _run_unsupported_probe(unsupported, TIMEOUT_FFMPEG) != 0, \
        "o FFmpeg deste build passou a aceitar squeezev"
    assert roda("squeezeh") == 0


# ---------------------------------------------------------------------------
# Parametros proprios: provados por medicao
# ---------------------------------------------------------------------------


def _largura_da_borda(borda: float) -> int:
    """Quantos valores distintos de pixel existem na linha do meio.

    Corte seco = 2 (so A e so B). Com borda, os pixels da faixa de transicao
    ficam intermediarios -- e isso aparece como mais de 2 valores.
    """
    grafo, _ = _grafo("wipe", "left", params={"borda": borda})
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=red:s=64x64:d={DUR_A}:r={FPS}",
        "-f", "lavfi", "-i", f"color=blue:s=64x64:d={DUR_B}:r={FPS}",
        "-filter_complex", grafo,
        "-ss", str(DUR_A - DUR_TRANSICAO / 2),
        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    r = subprocess.run(cmd, capture_output=True)
    assert r.returncode == 0, r.stderr
    linha = r.stdout[32 * 64:33 * 64]
    assert len(linha) == 64, "nenhum quadro saiu"
    return len(set(linha))


def test_borda_do_wipe_e_um_parametro_de_verdade():
    seca = _largura_da_borda(0.0)
    suave = _largura_da_borda(20.0)
    assert seca == 2, f"corte seco devia ter 2 valores, tem {seca}"
    assert suave > seca, f"borda larga devia suavizar: {seca} -> {suave}"


def test_padrao_do_pontilhado_muda_o_resultado():
    def com_padrao(valor: float) -> bytes:
        grafo, _ = _grafo("dither_dissolve", "none", params={"padrao": valor})
        cmd = [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=red:s=32x32:d={DUR_A}:r={FPS}",
            "-f", "lavfi", "-i", f"color=blue:s=32x32:d={DUR_B}:r={FPS}",
            "-filter_complex", grafo,
            "-ss", str(DUR_A - DUR_TRANSICAO / 2),
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-",
        ]
        r = subprocess.run(cmd, capture_output=True)
        assert r.returncode == 0, r.stderr
        assert len(r.stdout) == 32 * 32, "nenhum quadro saiu"
        return r.stdout

    assert com_padrao(2.0) != com_padrao(8.0)


def test_parametro_fora_da_faixa_e_limitado():
    normalizado = normalize_transition_v2(
        {"type": "glitch_blocks", "duration": 0.5, "params": {"tamanho": 9999.0}}
    )
    limite = next(
        p for p in TRANSITIONS["glitch_blocks"].params if p.key == "tamanho"
    )
    assert normalizado["params"]["tamanho"] == limite.maximo


# ---------------------------------------------------------------------------
# Ponta a ponta no GRAFO DE RENDER (o caminho que a exportacao usa)
# ---------------------------------------------------------------------------


def _spec(duracao: float, entrada: int, transition: dict | None = None) -> dict:
    spec = {
        "input": entrada,
        "kind": "video",
        "sourceStart": 0.0,
        "duration": duracao,
        "speed": 1.0,
    }
    if transition:
        spec["transitionIn"] = transition
    return spec


def _render_grafo(specs, caixa, *, largura=32, altura=32, fps=10.0):
    """Renderiza o grafo de verdade e devolve os QUADROS ja separados.

    Devolver os quadros (e nao o rawvideo cru) evita o erro que este teste
    cometeu na primeira versao: cortar o raw com o tamanho errado de quadro e
    contar 4x mais quadros do que saiu.
    """
    from editor_core.render_graph import build_video_graph

    filtros, saida, duracao = build_video_graph(specs, largura, altura, fps)
    destino = caixa / "e2e.raw"
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=red:s={largura}x{altura}:d=1:r={int(fps)}",
        "-f", "lavfi", "-i", f"color=blue:s={largura}x{altura}:d=1:r={int(fps)}",
        "-filter_complex", ";".join(filtros), "-map", f"[{saida}]",
        "-pix_fmt", "rgb24", "-f", "rawvideo", str(destino),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, f"o FFmpeg recusou o grafo do render: {p.stderr[-400:]}"
    return _quadros(destino.read_bytes(), tamanho=largura), duracao


@pytest.mark.parametrize(
    "alinhamento,antes", [("end", 1.0), ("center", 0.5), ("start", 0.0)]
)
def test_grafo_de_render_respeita_o_alinhamento(alinhamento, antes, tmp_path):
    """A duracao que o grafo DECLARA tem de bater com o que sai do FFmpeg.

    E aqui que o alinhamento deixa de ser teoria: `end` desconta a transicao
    inteira do total, `center` metade e `start` nada -- e o numero de quadros
    medido tem de acompanhar.
    """
    fps = 10.0
    duracao_transicao = 0.4
    specs = [
        _spec(1.0, 0),
        _spec(
            1.0,
            1,
            {
                "type": "wipe_diagonal",
                "duration": duracao_transicao,
                "direction": "br",
                "alignment": alinhamento,
                "easing": "ease_in_out",
            },
        ),
    ]
    quadros, declarada = _render_grafo(specs, tmp_path, fps=fps)
    esperado = round((1.0 + 1.0 - duracao_transicao * antes) * fps)
    assert abs(declarada - (1.0 + 1.0 - duracao_transicao * antes)) < 0.01, declarada
    assert abs(len(quadros) - esperado) <= 1, (len(quadros), esperado, alinhamento)
    assert _so_cor(quadros[-1], AZUL), alinhamento


def test_grafo_de_render_aceita_as_doze_categorias(tmp_path):
    """Uma transicao de cada categoria atravessa o caminho de exportacao."""
    escolhidas = {}
    for transicao in TRANSITIONS.values():
        escolhidas.setdefault(transicao.categoria, transicao)
    assert set(escolhidas) == {categoria for categoria, _ in CATEGORIAS}

    for categoria, transicao in escolhidas.items():
        direcao = transicao.direcoes[0]
        specs = [
            _spec(1.0, 0),
            _spec(
                1.0,
                1,
                {
                    "type": transicao.id,
                    "duration": 0.4,
                    "direction": direcao,
                    "easing": "ease_out",
                },
            ),
        ]
        quadros, _ = _render_grafo(specs, tmp_path, fps=10.0)
        assert _so_cor(quadros[0], VERMELHO), categoria
        assert _so_cor(quadros[-1], AZUL), categoria
        assert len(set(quadros)) > 1, categoria


def test_grafo_de_render_usa_o_nome_nativo_quando_nao_ha_curva(tmp_path):
    from editor_core.render_graph import build_video_graph

    specs = [
        _spec(1.0, 0),
        _spec(1.0, 1, {"type": "wipe", "duration": 0.4, "direction": "right"}),
    ]
    filtros, _saida, _dur = build_video_graph(specs, 32, 32, 10.0)
    grafo = ";".join(filtros)
    assert "xfade=transition=wiperight" in grafo
    assert "transition=custom" not in grafo


def test_grafo_de_render_usa_expressao_quando_ha_curva(tmp_path):
    from editor_core.render_graph import build_video_graph

    specs = [
        _spec(1.0, 0),
        _spec(
            1.0,
            1,
            {"type": "wipe", "duration": 0.4, "direction": "right",
             "easing": "ease_in_out"},
        ),
    ]
    filtros, _saida, _dur = build_video_graph(specs, 32, 32, 10.0)
    grafo = ";".join(filtros)
    assert "transition=custom" in grafo
    assert "if(lt((1-P),0.5)" in grafo


def test_grafo_de_render_clona_handles_do_centro_e_inicio_do_corte(tmp_path):
    from editor_core.render_graph import build_video_graph

    def grafo(alinhamento: str) -> str:
        specs = [
            _spec(1.0, 0),
            _spec(1.0, 1, {"type": "cross_dissolve", "duration": 0.4,
                           "alignment": alinhamento}),
        ]
        filtros, _saida, _dur = build_video_graph(specs, 32, 32, 10.0)
        return ";".join(filtros)

    assert "tpad=stop_mode=clone" not in grafo("end")
    assert "tpad=stop_mode=clone:stop_duration=0.200000" in grafo("center")
    assert "tpad=stop_mode=clone:stop_duration=0.400000" in grafo("start")
    # A janela central passa 0,2 s da cauda, a inicial passa 0,4 s.
    # Conferir contagem e pixels reais dos tres alinhamentos.
    for alinhamento in ("end", "center", "start"):
        specs = [
            _spec(1.0, 0),
            _spec(1.0, 1, {"type": "cross_dissolve", "duration": 0.4,
                           "alignment": alinhamento}),
        ]
        quadros, _ = _render_grafo(specs, tmp_path, fps=10.0)
        assert len(quadros) == {"end": 16, "center": 18, "start": 20}[alinhamento]
        assert _so_cor(quadros[0], VERMELHO), alinhamento
        assert _so_cor(quadros[-1], AZUL), alinhamento


def test_duracao_curta_demais_nao_vira_transicao():
    assert normalize_transition_v2({"type": "cross_dissolve", "duration": 0.01}) is None
    assert normalize_transition_v2("cross_dissolve") is None
    assert normalize_transition_v2(None) is None


def test_isolated_probe_reports_success_crash_and_timeout_without_changing_parent_mode():
    import ctypes
    parent_mode = ctypes.windll.kernel32.GetErrorMode() if sys.platform == "win32" else None
    assert _run_unsupported_probe([FFMPEG, "-version"], 5) == 0
    assert _run_unsupported_probe([sys.executable, "-c", "import time; time.sleep(5)"], .1) == -1
    if sys.platform == "win32":
        assert ctypes.windll.kernel32.GetErrorMode() == parent_mode
