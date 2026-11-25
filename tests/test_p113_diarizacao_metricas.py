"""P113: sobreposicao de falantes e silencio medidos sem audio/modelo/microfone."""
from __future__ import annotations

import pytest

from editor_core.common import EditorSuiteError
from editor_core.content_index import ContentIndexMixin
from editor_core.diarization_metrics import diarization_metrics


class _IndiceFalso(ContentIndexMixin):
    """So as tres leituras usadas pela medicao; nenhum disco ou FFmpeg."""

    def __init__(self, asset, index, labels=None):
        self.asset = asset
        self.index = index
        self.labels = labels or {}

    def get_project(self, pid):
        return {'assets': [self.asset]}

    def _asset_index(self, pid, asset):
        return self.index

    def _speaker_labels(self, pid, asset, index):
        return self.labels


def linha(start, end, speaker, row_id):
    return {'id': row_id, 'kind': 'speaker', 'start': start, 'end': end,
            'speakerId': speaker, 'text': speaker}


def test_single_speaker_gap_measures_silence_without_overlap():
    rows = [linha(0, 2, 'A', 'r1'), linha(4, 5, 'A', 'r2')]
    r = diarization_metrics(rows, end=6)
    assert r['window'] == [0.0, 6.0]
    assert r['speechSeconds'] == pytest.approx(3.0)
    assert r['silenceSeconds'] == pytest.approx(3.0)
    assert r['overlapSeconds'] == 0.0
    assert r['silenceIntervals'] == [[2.0, 4.0], [5.0, 6.0]]
    assert r['speakerSeconds'] == {'A': 3.0}
    assert r['speechRatio'] == pytest.approx(.5)


def test_two_speakers_overlap_is_measured_by_pair_and_by_window():
    rows = [linha(0, 2, 'A', 'r1'), linha(1.5, 3, 'B', 'r2'), linha(5, 6, 'A', 'r3')]
    r = diarization_metrics(rows, end=7)
    assert r['speechSeconds'] == pytest.approx(4.0)
    assert r['overlapSeconds'] == pytest.approx(.5)
    assert r['overlapByPair'] == {'A|B': .5}
    assert r['overlapIntervals'] == [[1.5, 2.0]]
    assert r['speakerSeconds'] == {'A': 3.0, 'B': 1.5}
    assert r['overlapRatio'] == pytest.approx(.5 / 7, abs=1e-5)
    assert r['overlapSpeechRatio'] == pytest.approx(.125)


def test_three_simultaneous_speakers_count_each_pair_once():
    rows = [linha(0, 3, 'A', 'r1'), linha(1, 4, 'B', 'r2'), linha(1.5, 2.5, 'C', 'r3')]
    r = diarization_metrics(rows, end=4)
    assert r['overlapSeconds'] == pytest.approx(2.0)
    assert r['overlapByPair'] == {'A|B': 2.0, 'A|C': 1.0, 'B|C': 1.0}
    assert [s['speakers'] for s in r['segments'] if s['overlap']] == [
        ['A', 'B'], ['A', 'B', 'C'], ['A', 'B']]


def test_reference_scores_penalize_false_overlap_and_missed_speech():
    detected = [linha(0, 2, 'A', 'd1'), linha(1, 3, 'B', 'd2'), linha(6, 7, 'A', 'd3')]
    reference = [linha(0, 2, 'X', 'e1'), linha(1.5, 3, 'Y', 'e2')]
    r = diarization_metrics(detected, end=7, reference=reference)
    ref = r['reference']
    assert ref['speech']['precision'] < 1.0 and ref['speech']['recall'] == pytest.approx(1.0)
    assert ref['overlap']['precision'] < 1.0 and ref['overlap']['recall'] == pytest.approx(1.0)
    assert ref['silence']['precision'] == pytest.approx(1.0)
    assert ref['silence']['recall'] < 1.0
    assert ref['overlap']['f1'] < 1.0
    # Nomes diferentes na referencia nao contam como erro de falante.
    assert ref['speakerCount'] == 2


def test_invalid_rows_are_ignored_and_window_clips_intervals():
    rows = [
        {'start': None, 'end': 3, 'speakerId': 'A'},
        {'start': float('nan'), 'end': 2, 'speakerId': 'A'},
        {'start': 3, 'end': 1, 'speakerId': 'A'},
        {'start': -2, 'end': 1, 'speakerId': 'A'},
        {'start': 2, 'end': 9, 'speakerId': 'B'},
        'nao-e-dict',
    ]
    r = diarization_metrics(rows, start=0, end=4)
    assert r['rowCount'] == 2
    assert r['speechIntervals'] == [[0.0, 1.0], [2.0, 4.0]]
    assert r['silenceIntervals'] == [[1.0, 2.0]]
    assert r['overlapSeconds'] == 0.0


def test_window_defaults_to_last_row_end():
    r = diarization_metrics([linha(0, 2, 'A', 'r1'), linha(3, 4, 'A', 'r2')])
    assert r['window'] == [0.0, 4.0]
    assert r['silenceSeconds'] == pytest.approx(1.0)
    assert diarization_metrics([])['windowSeconds'] == 0.0


def test_index_integration_applies_manual_labels_and_asset_window():
    asset = {'assetId': 'midia1', 'duration': 6.0}
    rows = [linha(0, 2, 'speaker-1', 'r1'), linha(1.5, 3, 'speaker-2', 'r2')]
    index = {'complete': True, 'rows': rows}
    fake = _IndiceFalso(asset, index, labels={'r1': 'Ana', 'r2': 'Bia'})
    r = fake.speaker_diarization_metrics('p', 'midia1')
    assert r['complete'] is True and r['assetId'] == 'midia1'
    assert r['window'] == [0.0, 6.0]
    assert r['overlapByPair'] == {'Ana|Bia': .5}
    assert r['silenceIntervals'] == [[3.0, 6.0]]
    assert 'speaker-1|speaker-2' not in r['overlapByPair']


def test_index_integration_without_valid_index_or_asset():
    asset = {'assetId': 'midia1', 'duration': 4.0}
    assert _IndiceFalso(asset, None).speaker_diarization_metrics('p', 'midia1') is None
    with pytest.raises(EditorSuiteError) as erro:
        _IndiceFalso(asset, {'complete': True, 'rows': []}).speaker_diarization_metrics('p', 'outra')
    assert erro.value.code == 'ASSET_NOT_FOUND'


def test_negative_start_clamps_window_consistently():
    r = diarization_metrics([linha(0, 2, 'A', 'r1')], start=-3.0, end=4.0)
    assert r['window'] == [0.0, 4.0]
    assert r['windowSeconds'] == pytest.approx(4.0)
    assert r['speechSeconds'] == pytest.approx(2.0)
    assert r['silenceSeconds'] == pytest.approx(2.0)


def test_whitespace_only_speaker_labels_fallback():
    rows = [
        {'start': 0, 'end': 1, 'speakerLabel': '   ', 'speakerId': 'Ana', 'text': 'oi'},
        {'start': 1, 'end': 2, 'speakerLabel': '', 'speakerId': '  ', 'text': '   '},
        {'start': 2, 'end': 3, 'speakerId': 0, 'text': 'zero'},
    ]
    r = diarization_metrics(rows, end=3.0, label_key='speakerLabel')
    assert r['speakerSeconds'] == {'0': 1.0, '?': 1.0, 'Ana': 1.0}


def test_index_integration_ignores_malformed_asset_duration():
    rows = [linha(0, 1.5, 'A', 'r1'), linha(2.0, 3.0, 'B', 'r2')]
    index = {'complete': True, 'rows': rows}
    for bad_duration in ('desconhecida', float('nan'), float('inf'), -2.0, True):
        fake = _IndiceFalso({'assetId': 'midia1', 'duration': bad_duration}, index)
        r = fake.speaker_diarization_metrics('p', 'midia1')
        assert r['window'] == [0.0, 3.0]
        assert r['speechSeconds'] == pytest.approx(2.5)
        assert r['silenceSeconds'] == pytest.approx(0.5)
