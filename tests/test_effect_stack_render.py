"""Item 43 (correcao): o registro de efeitos tem de CHEGAR ao render.

O defeito que este modulo tranca: o registro de 49 efeitos existia, tinha
teste e nao estava ligado a nada. `ClipEffect.type` era um `Literal` de seis
nomes e `render_graph.normalize_effects` filtrava por `EFFECT_RANGES` (os
mesmos seis) -- entao aplicar `pixelate` num clipe era **descartado em
silencio**: o efeito entrava no projeto, a interface mostrava, e o export
saia sem ele. Sem erro, sem aviso.

Aqui a prova e sempre EXECUTANDO: os filtros sao montados pelo grafo real
(`build_video_graph`) e o pixel e medido.

O segundo defeito e de ordem: `effects_filter` montava o `eq` SEMPRE na
frente, entao a pilha [blur, brightness] saia como brilho-antes-do-blur --
ao contrario do que o usuario montou. Para pares que comutam isso nao muda o
pixel; para pares que NAO comutam (pixelate com gblur) muda a imagem.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from editor_core.common import ClipEffect  # noqa: E402
from editor_core.effects_registry import EFFECTS  # noqa: E402
from editor_core.render_graph import (  # noqa: E402
    EFFECT_RANGES,
    build_video_graph,
    effects_filter,
    normalize_effects,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
LARGURA = ALTURA = 48
FPS = 10.0
DURACAO = 0.5

# Piso de diferenca em bytes para "o efeito fez alguma coisa". Ver o comentario
# do teste parametrizado: `!=` sozinho passa com um byte de arredondamento.
MIN_DIFERENCA = 32

# A fonte NAO pode ser preto-e-branco puro. Medido, com um xadrez 0/255 e
# saida em `gray`, SEIS efeitos do registro saiam IDENTICOS ao quadro sem
# efeito nenhum -- e o defeito era do arnes, nao do codigo:
#
#   pixelate  blocos de 12 numa borda de 24 -> 24 e multiplo de 12, imagem igual
#   posterize 0 e 255 sao pontos fixos de qualquer numero de niveis
#   exposure  255 * 1.23 trunca em 255 e 0 continua 0
#   hue / color_balance  mexem em croma, que `-pix_fmt gray` descarta
#   sharpen   nao ha gradiente para o overshoot; 0 e 255 saturam de volta
#
# Com tons intermediarios e cor, em `rgb24`, os doze ficam visiveis. Os
# retangulos tem largura 7, 5 e 13 -- nenhuma multipla de 12 -- para o
# `pixelate` nao cair exatamente na borda que ele agrupa.
FONTE_TOM_E_COR = (
    f"color=c=0x203040:s={LARGURA}x{ALTURA}:d={DURACAO}:r={int(FPS)},"
    "drawbox=x=0:y=0:w=7:h=7:c=0xE0C040:t=fill,"
    "drawbox=x=9:y=3:w=5:h=11:c=0x40A0E0:t=fill,"
    "drawbox=x=30:y=20:w=13:h=9:c=0xA04060:t=fill"
)


def _pixels(dados: bytes):
    """Triplas RGB do quadro (a saida e `rgb24`, um byte por canal)."""
    return [
        (dados[i], dados[i + 1], dados[i + 2]) for i in range(0, len(dados), 3)
    ]


def _render_efeitos(efeitos, tmp_path) -> bytes:
    """Um clipe so, com a pilha de efeitos, renderizado de verdade."""
    spec = {
        "input": 0,
        "kind": "video",
        "sourceStart": 0.0,
        "duration": DURACAO,
        "speed": 1.0,
        "effects": efeitos,
    }
    filtros, saida, _dur = build_video_graph([spec], LARGURA, ALTURA, FPS)
    destino = tmp_path / "efeito.raw"
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", FONTE_TOM_E_COR,
        "-filter_complex", ";".join(filtros), "-map", f"[{saida}]",
        "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", str(destino),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, f"o FFmpeg recusou o grafo: {p.stderr[-400:]}"
    assert p.stderr.strip() == "", p.stderr
    dados = destino.read_bytes()
    assert len(dados) == LARGURA * ALTURA * 3, len(dados)
    return dados


# ---------------------------------------------------------------------------
# O modelo do projeto: era um `Literal` de seis nomes
# ---------------------------------------------------------------------------


def test_o_modelo_aceita_um_efeito_do_registro():
    """Era aqui que o catalogo morria: `type` so aceitava seis nomes."""
    efeito = ClipEffect(type="pixelate", params={"size": 24.0})
    assert efeito.type == "pixelate"
    assert efeito.params == {"size": 24.0}


def test_o_modelo_deixa_o_efeito_do_registro_atravessar_o_dump():
    """O caminho completo: modelo -> `model_dump` -> normalizacao do render."""
    efeito = ClipEffect(type="pixelate", params={"size": 24.0}, id="e9").model_dump()
    saida = normalize_effects([efeito])
    assert len(saida) == 1, "o efeito do registro se perdeu entre o modelo e o render"
    assert saida[0]["type"] == "pixelate"
    assert saida[0]["params"]["size"] == pytest.approx(24.0)


def test_o_modelo_nao_deixa_entrar_tipo_inventado():
    """Cai no padrao em vez de estourar: um projeto gravado tem de abrir."""
    assert ClipEffect(type="nao_existe").type == "brightness"
    assert ClipEffect(type="").type == "brightness"
    # Um nome legado continua valendo.
    assert ClipEffect(type="Blur").type == "blur"


# ---------------------------------------------------------------------------
# A fonte de teste: se ela ficar cega, todo o resto deste modulo vira teatro
# ---------------------------------------------------------------------------


def test_a_fonte_de_teste_tem_meio_tom_e_cor(tmp_path):
    """Trava o arnes: sem isto, seis efeitos sairiam 'iguais' por construcao.

    Nao e paranoia -- foi exatamente o que aconteceu. O quadro tem de ter
    mais do que dois niveis (senao `posterize` e `exposure` sao invisiveis) e
    tem de ter croma (senao `hue` e `color_balance` sao invisiveis).

    O que se mede aqui e o FUNDO dominante, nao o intervalo bruto: nas bordas
    dos retangulos o vai-e-vem yuv420p -> rgb24 produz 0 e 12 por subamostragem
    de croma, e exigir "nenhum canal em 0" reprovaria uma fonte boa.
    """
    quadro = _pixels(_render_efeitos([], tmp_path))
    contagem = Counter(quadro)
    fundo, quantos = contagem.most_common(1)[0]
    assert quantos > len(quadro) // 2, "a fonte nao tem um fundo dominante"
    assert all(0 < canal < 255 for canal in fundo), (
        f"o fundo virou preto ou branco puro {fundo}: `posterize` e `exposure` "
        "ficariam cegos"
    )
    assert len(contagem) >= 4, f"a fonte tem poucas cores: {len(contagem)}"
    assert [p for p in contagem if max(p) - min(p) > 20], (
        "a fonte perdeu a cor: `hue` e `color_balance` ficariam cegos"
    )


# ---------------------------------------------------------------------------
# O efeito do registro nao pode mais ser descartado
# ---------------------------------------------------------------------------


def test_efeito_do_registro_sobrevive_a_normalizacao():
    """Era AQUI que o efeito sumia."""
    entrada = [{"type": "pixelate", "params": {"size": 12.0}, "id": "e1"}]
    saida = normalize_effects(entrada)
    assert len(saida) == 1, "o efeito do registro foi descartado em silencio"
    assert saida[0]["type"] == "pixelate"
    assert saida[0]["params"]["size"] == pytest.approx(12.0)
    assert saida[0]["id"] == "e1"


def test_todos_os_efeitos_do_registro_atravessam_a_normalizacao():
    for efeito_id in EFFECTS:
        saida = normalize_effects([{"type": efeito_id}])
        assert len(saida) == 1, f"{efeito_id} sumiu na normalizacao"
        assert saida[0]["type"] == efeito_id


def test_parametro_fora_da_faixa_e_preso_no_limite_do_registro():
    saida = normalize_effects([{"type": "pixelate", "params": {"size": 9999.0}}])
    limite = next(p for p in EFFECTS["pixelate"].params if p.key == "size")
    assert saida[0]["params"]["size"] == pytest.approx(limite.maximo)


def test_efeito_desconhecido_continua_sendo_descartado():
    """Descartar o que nao existe e o certo; descartar o que existe era o bug."""
    assert normalize_effects([{"type": "nao_existe"}]) == []


def test_efeito_do_registro_desligado_continua_na_pilha():
    saida = normalize_effects([{"type": "pixelate", "enabled": False}])
    assert len(saida) == 1
    assert saida[0]["enabled"] is False


def test_os_seis_legados_nao_regridem():
    """Valor neutro continua sendo descartado; o resto continua igual."""
    assert normalize_effects([{"type": "brightness", "value": 0.0}]) == []
    assert normalize_effects([{"type": "blur", "value": 0.0}]) == []
    assert normalize_effects([{"type": "contrast", "value": 1.0}]) == []
    saida = normalize_effects([{"type": "brightness", "value": 5.0}])
    assert saida[0]["value"] == pytest.approx(EFFECT_RANGES["brightness"][1])


def test_colisao_de_nome_vale_o_legado():
    """`saturation` existe nos dois catalogos; o legado ganha (documentado)."""
    saida = normalize_effects([{"type": "saturation", "value": 1.5}])
    assert saida[0] == {"type": "saturation", "value": 1.5}
    assert "params" not in saida[0]


# ---------------------------------------------------------------------------
# Ordem da pilha
# ---------------------------------------------------------------------------


def test_effects_filter_preserva_a_ordem():
    blur_antes = effects_filter(
        [{"type": "blur", "value": 4.0}, {"type": "brightness", "value": 0.5}]
    )
    brilho_antes = effects_filter(
        [{"type": "brightness", "value": 0.5}, {"type": "blur", "value": 4.0}]
    )
    assert blur_antes == "gblur=sigma=4.000000,eq=brightness=0.500000"
    assert brilho_antes == "eq=brightness=0.500000,gblur=sigma=4.000000"
    assert blur_antes != brilho_antes


def test_eq_agrupa_so_os_consecutivos():
    filtro = effects_filter(
        [
            {"type": "brightness", "value": 0.2},
            {"type": "contrast", "value": 1.2},
            {"type": "blur", "value": 2.0},
            {"type": "saturation", "value": 1.5},
        ]
    )
    assert filtro == (
        "eq=brightness=0.200000:contrast=1.200000,"
        "gblur=sigma=2.000000,"
        "eq=saturation=1.500000"
    )


def test_ordem_muda_o_pixel_de_verdade(tmp_path):
    """`pixelate` e `gblur` NAO comutam: a imagem tem de sair diferente.

    Quadro liso passaria por acidente (os dois davam a mesma cor). Sao os
    retangulos de borda dura que separam "bloco borrado" de "borrao
    quadriculado".
    """
    primeiro = _render_efeitos(
        [{"type": "pixelate", "params": {"size": 12.0}},
         {"type": "gaussian_blur", "params": {"sigma": 3.0}}],
        tmp_path,
    )
    segundo = _render_efeitos(
        [{"type": "gaussian_blur", "params": {"sigma": 3.0}},
         {"type": "pixelate", "params": {"size": 12.0}}],
        tmp_path,
    )
    assert primeiro != segundo, "a ordem da pilha nao chegou ao render"


def test_efeito_do_registro_muda_o_pixel(tmp_path):
    """Ponta a ponta: o efeito entra no grafo e o quadro muda."""
    sem = _render_efeitos([], tmp_path)
    com = _render_efeitos([{"type": "pixelate", "params": {"size": 24.0}}], tmp_path)
    assert sem != com, "o efeito nao fez nada no quadro"


def test_efeito_desligado_nao_muda_o_pixel(tmp_path):
    sem = _render_efeitos([], tmp_path)
    desligado = _render_efeitos(
        [{"type": "pixelate", "params": {"size": 24.0}, "enabled": False}], tmp_path
    )
    assert sem == desligado


# ---------------------------------------------------------------------------
# Itens 15/78/80 (pilha composta): mestre + clipe + trilha nessa ordem.
# A prova e em duas camadas: o EMPILHAMENTO (ordem e fontes, puro) e o PIXEL
# (a pilha empilhada atravessa o grafo e muda o quadro de verdade).
# ---------------------------------------------------------------------------


def test_pilha_composta_empilha_mestre_clipe_trilha():
    """Ordem de aplicacao: mestre (asset) -> clipe -> trilha."""
    from editor_core.render import RenderMixin

    projeto = {
        "assets": [
            {"assetId": "a1", "masterEffects": [{"id": "m1", "type": "brightness", "value": 0.2}]}
        ],
        "tracks": [{"trackId": "video", "effects": [{"id": "t1", "type": "blur", "value": 2.0}]}],
    }
    clipe = {
        "assetId": "a1",
        "trackId": "video",
        "effects": [{"id": "c1", "type": "contrast", "value": 1.2}],
    }
    pilha = RenderMixin._stacked_clip_effects(projeto, clipe)
    assert [e["id"] for e in pilha] == ["m1", "c1", "t1"]


def test_pilha_composta_sem_mestre_nem_trilha_e_so_o_clipe():
    """Projeto antigo (sem as chaves) renderiza como antes: so o clipe."""
    from editor_core.render import RenderMixin

    projeto = {"assets": [{"assetId": "a1"}], "tracks": [{"trackId": "video"}]}
    clipe = {
        "assetId": "a1",
        "trackId": "video",
        "effects": [{"id": "c1", "type": "contrast", "value": 1.2}],
    }
    pilha = RenderMixin._stacked_clip_effects(projeto, clipe)
    assert [e["id"] for e in pilha] == ["c1"]
    assert RenderMixin._stacked_clip_effects(projeto, {"assetId": "x"}) == []


def test_pilha_composta_do_mestre_muda_o_pixel(tmp_path):
    """O efeito do mestre chega ao quadro (mesma fonte do arnes)."""
    sem = _render_efeitos([], tmp_path)
    com_mestre = _render_efeitos(
        [{"id": "m1", "type": "brightness", "value": 0.5}], tmp_path
    )
    diferentes = sum(1 for a, b in zip(sem, com_mestre, strict=False) if a != b)
    assert diferentes >= MIN_DIFERENCA, "o efeito do mestre nao fez nada no quadro"


def _brilho_medio(caminho: Path, tmp_path: Path, quando: float = 0.5) -> float:
    """Brilho medio (0..255) de um quadro do MP4 exportado."""
    quadro = tmp_path / f"q-{quando}.raw"
    p = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(quando), "-i", str(caminho),
            "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", str(quadro),
        ],
        capture_output=True, text=True,
    )
    assert p.returncode == 0, f"nao extrai o quadro: {p.stderr[-400:]}"
    dados = quadro.read_bytes()
    assert dados, "quadro vazio"
    return sum(dados) / len(dados)


def _exporta(suite, project_id: str, tmp_path: Path) -> Path:
    """Exporta preview e espera o job; devolve o MP4 final (valida FFprobe)."""
    import time as _time

    from editor_suite import RenderCreate

    projeto = suite.get_project(project_id)
    job = suite.start_render(
        project_id,
        RenderCreate(expectedRevision=projeto["revision"], profile="preview", encoder="cpu"),
    )
    limite = _time.time() + 180.0
    while _time.time() < limite:
        estado = suite.get_job(job["jobId"])
        if estado["status"] in {"completed", "failed", "canceled", "interrupted"}:
            break
        _time.sleep(0.2)
    estado = suite.get_job(job["jobId"])
    assert estado["status"] == "completed", estado.get("error") or estado.get("message")
    export_id = estado["result"]["export"]["exportId"]
    caminho, _meta = suite.export_path(project_id, export_id)
    assert caminho.is_file()
    return caminho


def test_mestre_vale_para_todas_as_instancias_no_export(tmp_path):
    """Ponta a ponta (item 78): DUAS instancias do mesmo asset, um efeito no
    mestre — os dois trechos do MP4 saem mais claros. E a promessa do
    recurso: editar uma vez, valer em todo lugar."""
    import tempfile as _tf

    from app.bootstrap import create_suite, shutdown_suite
    from editor_suite import ClipCreate, ProjectCreate

    raiz = Path(_tf.mkdtemp(prefix="pvs-mestre-"))
    try:
        fonte = raiz / "cinza.mp4"
        subprocess.run(
            [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=0x404040:s=320x240:d=2:r=24",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(fonte),
            ],
            check=True,
        )
        suite = create_suite(raiz / "suite")
        try:
            projeto = suite.create_project(ProjectCreate(name="Mestre"))
            pid = projeto["projectId"]
            asset = suite.add_local_file(pid, fonte)
            for _ in range(2):
                atual = suite.get_project(pid)
                suite.add_clip(
                    pid,
                    ClipCreate(
                        expectedRevision=atual["revision"],
                        track="video",
                        assetId=asset["assetId"],
                    ),
                )
            base = _exporta(suite, pid, tmp_path)
            b0a = _brilho_medio(base, tmp_path, quando=0.5)
            b0b = _brilho_medio(base, tmp_path, quando=2.5)

            atual = suite.get_project(pid)
            suite.set_master_effects(
                pid,
                asset["assetId"],
                int(atual["revision"]),
                [{"id": "m1", "type": "brightness", "value": 0.5, "enabled": True}],
            )
            claro = _exporta(suite, pid, tmp_path)
            b1a = _brilho_medio(claro, tmp_path, quando=0.5)
            b1b = _brilho_medio(claro, tmp_path, quando=2.5)
            # As DUAS instancias clareiam com folga (piso: 10 niveis em 255).
            assert b1a - b0a >= 10, (b0a, b1a)
            assert b1b - b0b >= 10, (b0b, b1b)
        finally:
            shutdown_suite(suite)
    finally:
        import shutil as _sh

        _sh.rmtree(raiz, ignore_errors=True)


def test_trilha_fecha_a_cadeia_no_export(tmp_path):
    """Ponta a ponta (item 80): efeito na trilha clareia o clipe dela."""
    import tempfile as _tf

    from app.bootstrap import create_suite, shutdown_suite
    from editor_suite import ClipCreate, ProjectCreate, TrackPatch

    raiz = Path(_tf.mkdtemp(prefix="pvs-trilha-"))
    try:
        fonte = raiz / "cinza.mp4"
        subprocess.run(
            [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=0x404040:s=320x240:d=2:r=24",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(fonte),
            ],
            check=True,
        )
        suite = create_suite(raiz / "suite")
        try:
            projeto = suite.create_project(ProjectCreate(name="Trilha"))
            pid = projeto["projectId"]
            asset = suite.add_local_file(pid, fonte)
            atual = suite.get_project(pid)
            suite.add_clip(
                pid,
                ClipCreate(
                    expectedRevision=atual["revision"],
                    track="video",
                    assetId=asset["assetId"],
                ),
            )
            base = _exporta(suite, pid, tmp_path)
            b0 = _brilho_medio(base, tmp_path)

            atual = suite.get_project(pid)
            suite.patch_track(
                pid,
                "video",
                TrackPatch(
                    expectedRevision=atual["revision"],
                    effects=[{"id": "t1", "type": "brightness", "value": 0.5}],
                ),
            )
            claro = _exporta(suite, pid, tmp_path)
            b1 = _brilho_medio(claro, tmp_path)
            assert b1 - b0 >= 10, (b0, b1)
        finally:
            shutdown_suite(suite)
    finally:
        import shutil as _sh

        _sh.rmtree(raiz, ignore_errors=True)


@pytest.mark.parametrize(
    "efeito_id",
    ["gaussian_blur", "sharpen", "pixelate", "edge_detect", "posterize", "rotate",
     "zoom", "flip_horizontal", "film_grain", "color_balance", "exposure", "hue"],
)
def test_efeitos_do_registro_renderizam_pelo_grafo_do_clipe(efeito_id, tmp_path):
    """Uma amostra de cada categoria passa pelo caminho real de exportacao.

    O piso de diferenca nao e enfeite: `!=` sozinho passaria com um unico byte
    trocado por arredondamento, e o teste diria "o efeito chegou ao render"
    sem que ele tivesse feito nada. Medido, o menor dos doze fica em 719
    bytes (rotate); o piso de 32 e folgado e ainda assim pega o caso vazio.
    """
    sem = _render_efeitos([], tmp_path)
    com = _render_efeitos([{"type": efeito_id}], tmp_path)
    diferentes = sum(1 for a, b in zip(sem, com, strict=False) if a != b)
    assert diferentes >= MIN_DIFERENCA, (
        f"{efeito_id} renderizou igual a sem efeito nenhum (diferenca={diferentes})"
    )
