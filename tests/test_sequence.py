"""Sequence — o que a timeline toca em cada instante (suite rapida).

Modulo PURO: nenhum Qt, nenhum arquivo, nenhum FFmpeg. Toda a regra que
decide "qual clipe esta na tela e em que ponto do arquivo" e provada aqui;
o `PlayerController` so obedece.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.sequence import Sequence, SequenceClip, clip_from_mapping  # noqa: E402


def _clipe(
    clip_id: str,
    start: float,
    end: float,
    *,
    track: str = "video",
    kind: str = "video",
    source_start: float | None = None,
    speed: float = 1.0,
    muted: bool = False,
    volume: float = 1.0,
    audio_linked: bool = True,
) -> SequenceClip:
    return SequenceClip(
        clip_id=clip_id,
        track=track,
        asset_id=f"asset{clip_id}",
        kind=kind,
        start=start,
        end=end,
        source_start=start if source_start is None else source_start,
        source_end=end,
        speed=speed,
        muted=muted,
        volume=volume,
        audio_linked=audio_linked,
    )


# -- o clipe da vez ------------------------------------------------------
def test_um_clipe_cobre_o_proprio_intervalo():
    seq = Sequence([_clipe("a", 0.0, 5.0)])
    assert seq.visual_at(0.0).clip_id == "a"
    assert seq.visual_at(4.999).clip_id == "a"
    assert seq.visual_at(5.0) is None  # intervalo semiaberto


def test_clipes_que_se_tocam_nao_disputam_o_instante():
    """O quadro da emenda pertence a UM clipe — senao ele pisca duas vezes."""
    seq = Sequence([_clipe("a", 0.0, 5.0), _clipe("b", 5.0, 9.0, source_start=5.0)])
    assert seq.visual_at(4.999).clip_id == "a"
    assert seq.visual_at(5.0).clip_id == "b"
    assert seq.is_gap(5.0) is False


def test_vazio_entre_clipes_e_vazio_de_verdade():
    seq = Sequence([_clipe("a", 0.0, 5.0), _clipe("b", 8.0, 12.0, source_start=0.0)])
    assert seq.is_gap(6.0) is True
    assert seq.visual_at(6.0) is None
    assert seq.playable_at(6.0) is None
    assert seq.visual_at(8.0).clip_id == "b"


def test_overlay_ganha_do_video():
    seq = Sequence(
        [
            _clipe("base", 0.0, 10.0),
            _clipe("topo", 2.0, 4.0, track="overlay", source_start=0.0),
        ]
    )
    assert seq.visual_at(1.0).clip_id == "base"
    assert seq.visual_at(3.0).clip_id == "topo"
    assert seq.visual_at(5.0).clip_id == "base"


def test_texto_nao_entra_como_imagem():
    """O player nao desenha texto: quem desenha e o render."""
    seq = Sequence([_clipe("t", 0.0, 3.0, track="text", kind="text")])
    assert seq.visual_at(1.0) is None
    assert seq.is_gap(1.0) is True


# -- tempo de origem -----------------------------------------------------
def test_tempo_de_origem_sem_velocidade():
    seq = Sequence([_clipe("a", 2.0, 7.0, source_start=10.0)])
    clip = seq.visual_at(3.5)
    assert clip.source_at(3.5) == 11.5
    assert clip.timeline_at(11.5) == 3.5


def test_velocidade_mapeia_ida_e_volta():
    """2x: um segundo de timeline anda DOIS segundos do arquivo."""
    clip = _clipe("a", 0.0, 5.0, source_start=0.0, speed=2.0)
    assert clip.source_at(1.0) == 2.0
    assert clip.timeline_at(2.0) == 1.0
    seq = Sequence([clip])
    assert seq.visual_at(4.9).clip_id == "a"
    assert seq.describe(1.0)["sourceTime"] == 2.0


# -- audio ---------------------------------------------------------------
def test_audio_do_video_conta_quando_vinculado():
    seq = Sequence([_clipe("a", 0.0, 5.0)])
    assert [c.clip_id for c in seq.audio_at(1.0)] == ["a"]


def test_video_desvinculado_nao_toca_som():
    seq = Sequence([_clipe("a", 0.0, 5.0, audio_linked=False)])
    assert seq.audio_at(1.0) == []


def test_clipe_mudo_e_volume_zero_saem_do_audio():
    seq = Sequence(
        [
            _clipe("a", 0.0, 5.0, muted=True),
            _clipe("b", 0.0, 5.0, track="music", kind="audio", volume=0.0),
        ]
    )
    assert seq.audio_at(1.0) == []


def test_musica_toca_onde_nao_ha_imagem():
    """Vazio de imagem com trilha: a previa nao pode ficar muda."""
    seq = Sequence(
        [
            _clipe("v", 0.0, 2.0),
            _clipe("m", 2.0, 6.0, track="music", kind="audio", source_start=0.0),
        ]
    )
    assert seq.is_gap(3.0) is True
    assert seq.playable_at(3.0).clip_id == "m"


def test_imagem_nao_e_tocavel_mas_ocupa_a_tela():
    seq = Sequence([_clipe("i", 0.0, 4.0, kind="image")])
    assert seq.visual_at(1.0).clip_id == "i"
    assert seq.playable_at(1.0) is None


# -- duracao, fronteiras e fim -------------------------------------------
def test_duracao_nunca_encolhe_por_causa_dos_clipes():
    seq = Sequence([_clipe("a", 0.0, 4.0)], duration=12.0)
    assert seq.duration == 12.0
    seq2 = Sequence([_clipe("a", 6.0, 10.0)], duration=0.0)
    assert seq2.duration == 10.0


def test_fronteiras_incluem_o_fim_do_ultimo_clipe():
    seq = Sequence([_clipe("a", 0.0, 5.0), _clipe("b", 8.0, 12.0)], duration=12.0)
    assert seq.boundaries() == [0.0, 5.0, 8.0, 12.0]
    assert seq.next_boundary(4.0) == 5.0
    assert seq.next_boundary(5.0) == 8.0
    assert seq.next_boundary(12.0) is None


def test_fim_e_clamp():
    seq = Sequence([_clipe("a", 0.0, 5.0)])
    assert seq.at_end(5.0) is True
    assert seq.at_end(4.9) is False
    assert seq.clamp(99.0) == 5.0
    assert seq.clamp(-3.0) == 0.0


# -- conversao do dado do controlador ------------------------------------
def test_from_tracks_le_o_formato_do_qml():
    tracks = [
        {
            "trackId": "video",
            "clips": [
                {
                    "clipId": "vid1",
                    "track": "video",
                    "assetId": "assetvid1",
                    "kind": "video",
                    "timelineStart": 0.0,
                    "timelineEnd": 5.0,
                    "duration": 5.0,
                    "sourceStart": 0.0,
                    "sourceEnd": 5.0,
                    "speed": 1.0,
                    "volume": 1.0,
                    "muted": False,
                    "audioLinked": True,
                }
            ],
        }
    ]
    seq = Sequence.from_tracks(tracks, duration=5.0, fps=60.0)
    assert seq.fps == 60.0
    assert seq.visual_at(2.0).clip_id == "vid1"


def test_clipe_sem_duracao_e_descartado():
    """Sem duracao nao ha candidato a tocar — e nao pode estourar."""
    assert clip_from_mapping({"clipId": "x", "track": "video"}) is None
    assert clip_from_mapping({"track": "video", "timelineStart": 0, "timelineEnd": 5}) is None
    assert clip_from_mapping("nao e dicionario") is None


def test_from_project_resolve_o_tipo_pelo_asset():
    project = {
        "duration": 6.0,
        "settings": {"fps": 30.0},
        "assets": [{"assetId": "assetvid1", "kind": "video"}],
        "clips": [
            {
                "clipId": "vid1",
                "track": "video",
                "assetId": "assetvid1",
                "timelineStart": 0.0,
                "duration": 6.0,
                "sourceStart": 0.0,
                "sourceEnd": 6.0,
                "speed": 1.0,
            }
        ],
    }
    seq = Sequence.from_project(project)
    assert seq.playable_at(1.0).clip_id == "vid1"


def test_describe_e_a_fotografia_do_instante():
    seq = Sequence([_clipe("a", 0.0, 5.0), _clipe("b", 8.0, 12.0)])
    dentro = seq.describe(2.0)
    assert dentro["clipId"] == "a"
    assert dentro["gap"] is False
    assert dentro["audio"] == ["a"]
    vazio = seq.describe(6.0)
    assert vazio["gap"] is True
    assert vazio["clipId"] == ""
